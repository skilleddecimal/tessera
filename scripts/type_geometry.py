#!/usr/bin/env python3
"""Type Geometry: Shape-First Detection and Generation.

Registry-based system for:
  1. Early type inference from shape signatures (prstGeom, custGeom, radial)
  2. Type-specific geometry metadata extraction (Cat 37-93)
  3. Type-specific generation dispatch (GENERATOR_REGISTRY)

Shape-First Architecture: infer type BEFORE axis detection. Type drives axis,
learning strategy, and generation path.

Categories follow the template genome Excel (Cat 37-93).
"""

import hashlib
import math
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Callable, Optional, Any

# ---------------------------------------------------------------------------
# Namespace for OOXML parsing
# ---------------------------------------------------------------------------
NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
}

# Slide dimensions in EMU
SLIDE_CX = 12192000
SLIDE_CY = 6858000

# ---------------------------------------------------------------------------
# Registries
# ---------------------------------------------------------------------------
DETECTOR_REGISTRY: Dict[str, Callable] = {}
GENERATOR_REGISTRY: Dict[str, Callable] = {}


def register_detector(type_name: str):
    """Decorator to register a type-specific geometry detector."""
    def wrapper(fn):
        DETECTOR_REGISTRY[type_name] = fn
        return fn
    return wrapper


def register_generator(type_name: str):
    """Decorator to register a type-specific generator.

    Generator signature: fn(desc, target_count) -> List[Dict] or None.
    Return None to fall through to the existing canonical path.
    """
    def wrapper(fn):
        GENERATOR_REGISTRY[type_name] = fn
        return fn
    return wrapper


# ---------------------------------------------------------------------------
# TypeInference — result of early shape-level type detection
# ---------------------------------------------------------------------------

@dataclass
class TypeInference:
    """Result of shape-first type inference, run BEFORE axis detection."""
    fine_type: str = ""                     # e.g. "funnel", "chevron_process"
    confidence: float = 0.0                 # 0.0 - 1.0
    candidates: List[Tuple[str, float]] = field(default_factory=list)  # [(type, score)]
    source: str = ""                        # "preset", "radial", "grid", "taper", "spread"
    signals: Dict[str, float] = field(default_factory=dict)  # feature vector from classification


@dataclass
class FitnessResult:
    """Decomposed fitness result — exposes internal signals for ML feature extraction."""
    score: float = 0.0
    fine_type: str = ""
    signals: Dict[str, float] = field(default_factory=dict)


# Type → axis mapping (drives axis assignment when confidence ≥ 0.7)
_TYPE_AXIS_MAP = {
    # Vertical types
    "funnel": "vertical", "pyramid": "vertical", "frustum": "vertical",
    "hourglass": "vertical", "list": "vertical", "staircase": "vertical",
    "layer_cake": "vertical", "stacked_blocks": "vertical",
    "thermometer": "vertical", "battery": "vertical",
    # Horizontal types
    "chevron_process": "horizontal", "arrow_process": "horizontal",
    "horizontal_process": "horizontal", "ribbon": "horizontal",
    "timeline_linear": "horizontal", "roadmap": "horizontal",
    "bridge": "horizontal",
    # Radial types
    "cycle_circular_arrows": "radial", "donut_ring": "radial",
    "radial_hub_spoke": "radial", "wheel_orbit": "radial",
    "pie": "radial", "petal": "radial", "target": "radial",
    # Grid types
    "matrix": "grid", "quadrant": "grid", "grid_heatmap": "grid",
    "calendar": "grid", "comparison": "grid",
}


def detect_type_geometry(fine_type: str, desc, units, unit_elements,
                         parent_grp) -> Dict:
    """Run baseline + type-specific detector, return combined result.

    Args:
        fine_type: Fine-grained type string from infer_fine_type()
        desc: LayoutDescriptor instance
        units: desc.units (list of UnitInfo)
        unit_elements: List of lxml elements (spatially ordered)
        parent_grp: Parent group XML element

    Returns:
        Dict with at least category=37 baseline fields, plus type-specific
        fields if a detector is registered for fine_type.
    """
    result = _detect_baseline(fine_type, desc, units, unit_elements, parent_grp)

    detector = DETECTOR_REGISTRY.get(fine_type)
    if detector is not None:
        try:
            type_data = detector(desc, units, unit_elements, parent_grp)
            if type_data:
                result.update(type_data)
        except Exception:
            pass  # Graceful fallback — baseline is always present

    # ── Arc ring geometry extraction for radial custGeom templates ──
    # Runs after type-specific detector so visual_center and cycle_* fields
    # are already available.  Extracts true inner/outer ring radii from
    # custGeom vertices for parametric arc generation.
    family = _TYPE_FAMILY_MAP.get(fine_type, "linear")
    if family == "radial":
        try:
            cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
            arc_fields = _extract_arc_ring_geometry(
                desc, units, unit_elements, cg)
            if arc_fields:
                result.update(arc_fields)
        except Exception:
            pass

    return result


# ---------------------------------------------------------------------------
# Tier 0 reject — early exit for non-infographic slides
# ---------------------------------------------------------------------------

def _tier0_reject(units, unit_elements, structural_elements, slide_w, slide_h):
    """Check if slide content is NOT an infographic and should be rejected.

    Returns "reject_{reason}" string or None if slide is valid.
    """
    ns_a = NS['a']
    ns_p = NS['p']

    all_elements = list(unit_elements or [])
    if structural_elements:
        all_elements.extend(structural_elements)

    if not all_elements:
        return "reject_blank"

    # 1. blank: no units AND no structural elements (or all zero-area)
    if not units and not structural_elements:
        return "reject_blank"
    if not units:
        # Check if all structural elements are zero-area
        has_area = False
        for el in structural_elements:
            xfrm = el.find('.//{%s}xfrm' % ns_a)
            if xfrm is not None:
                ext = xfrm.find('{%s}ext' % ns_a)
                if ext is not None:
                    cx = int(ext.get('cx', 0))
                    cy = int(ext.get('cy', 0))
                    if cx > 0 and cy > 0:
                        has_area = True
                        break
        if not has_area:
            return "reject_blank"

    # 2. placeholder_only: all top-level sp have <p:ph> child in nvSpPr
    if all_elements:
        all_ph = True
        found_sp = False
        for el in all_elements:
            tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
            if tag == 'sp':
                found_sp = True
                nv = el.find('{%s}nvSpPr' % ns_p)
                if nv is None:
                    nv = el.find('{%s}nvSpPr' % ns_a)
                if nv is None:
                    all_ph = False
                    break
                ph = nv.find('{%s}ph' % ns_p)
                if ph is None:
                    all_ph = False
                    break
            elif tag in ('grpSp', 'graphicFrame', 'cxnSp'):
                all_ph = False
                break
        if found_sp and all_ph:
            return "reject_placeholder_only"

    # 3. native_table: graphicFrame containing a:tbl
    # Phase 4: No longer reject — tables are handled as opaque/companion elements
    # for el in all_elements:
    #     tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
    #     if tag == 'graphicFrame':
    #         if el.find('.//{%s}tbl' % ns_a) is not None:
    #             return "reject_native_table"

    # 4. native_chart: graphicFrame with chart URI
    # Phase 4: No longer reject — charts are preserved opaque
    # chart_uri = 'http://schemas.openxmlformats.org/drawingml/2006/chart'
    # for el in all_elements:
    #     tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
    #     if tag == 'graphicFrame':
    #         gd = el.find('.//{%s}graphicData' % ns_a)
    #         if gd is not None and gd.get('uri', '') == chart_uri:
    #             return "reject_native_chart"

    # 5. text_only: all units are sp with txBody but no prstGeom/custGeom,
    #    total area < 30% of slide
    if units:
        all_text = True
        total_area = 0
        for i, u in enumerate(units):
            total_area += u.cx * u.cy
            if i < len(unit_elements):
                el = unit_elements[i]
                tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
                if tag != 'sp':
                    all_text = False
                    break
                sp_pr = el.find('{%s}spPr' % ns_a)
                if sp_pr is None:
                    sp_pr = el.find('{%s}spPr' % ns_p)
                if sp_pr is not None:
                    if (sp_pr.find('{%s}prstGeom' % ns_a) is not None or
                            sp_pr.find('{%s}custGeom' % ns_a) is not None):
                        all_text = False
                        break
                # Must have txBody
                has_tx = (el.find('{%s}txBody' % ns_a) is not None or
                          el.find('{%s}txBody' % ns_p) is not None)
                if not has_tx:
                    all_text = False
                    break
            else:
                all_text = False
                break

        # M12 Fix: Don't reject text-only or image-only templates.
        # They are valid infographic types (list layouts, photo grids).
        # The old gates blocked legitimate templates from being learned.

    return None


# ---------------------------------------------------------------------------
# Early fine-type inference (Shape-First — runs BEFORE axis detection)
# ---------------------------------------------------------------------------

def infer_fine_type_early(units, unit_elements, parent_grp=None,
                         structural_elements=None,
                         slide_w=0, slide_h=0) -> TypeInference:
    """Infer infographic type using ML classifier with rules fallback.

    Priority:
    1. Preset shape scan (unambiguous shapes like chevrons)
    2. ML classifier (if trained model available)
    3. Rules-based fitness comparison (fallback)

    During transition (ML + rules both run):
    - If they agree → use ML result
    - If they disagree AND ML confidence < 0.70 → use rules result
    - If they disagree AND ML confidence >= 0.70 → use ML result

    Args:
        structural_elements: Optional list of non-unit XML elements from the
            slide (arcs, rings, connectors).
        slide_w, slide_h: Slide dimensions in EMU (for feature extraction).

    Returns TypeInference with fine_type, confidence, candidates, source.
    """
    if len(units) < 2:
        return TypeInference(fine_type="horizontal_process", confidence=0.3,
                             candidates=[], source="fallback")

    # --- Tier 0 reject: non-infographic slides ---
    reject = _tier0_reject(units, unit_elements, structural_elements,
                           slide_w, slide_h)
    if reject:
        return TypeInference(fine_type=reject, confidence=0.99,
                             candidates=[], source="tier0_reject")

    # --- Pre-check: Preset shape scan (unambiguous shapes like chevrons) ---
    preset_type, preset_conf = _detect_preset_signal(unit_elements)
    if preset_conf >= 0.95:
        # Unambiguous preset — skip fitness comparison
        return TypeInference(
            fine_type=preset_type, confidence=preset_conf,
            candidates=[(preset_type, preset_conf)], source="preset")

    # --- ML classification (primary path when model available) ---
    ml_result = _try_ml_classify(units, unit_elements, slide_w, slide_h,
                                 structural_elements)

    # --- Rules-based classification (fallback / validation) ---
    rules_result = _rules_classify(units, unit_elements, structural_elements,
                                   preset_type, preset_conf)

    # --- Decision: ML vs rules ---
    if ml_result is not None:
        rules_family = _TYPE_FAMILY_MAP.get(rules_result.fine_type, "linear")
        ml_family = ml_result.source  # already a family name

        if ml_family == rules_family:
            # Agreement — use ML result (finer-grained)
            return ml_result
        elif ml_result.confidence >= 0.70:
            # ML is confident and disagrees — trust ML
            return ml_result
        else:
            # ML is uncertain — fall back to rules
            return rules_result

    return rules_result


# ---------------------------------------------------------------------------
# Universal type inference — bypasses find_repeating_structure
# ---------------------------------------------------------------------------

def infer_type_universal(sp_tree, slide_w=SLIDE_CX, slide_h=SLIDE_CY
                         ) -> TypeInference:
    """Classify a slide's layout type from its raw spTree.

    This is the universal detection path that operates on ALL elements,
    not just the stages found by find_repeating_structure(). It chains:
      1. element_classifier → filter stage elements from decoratives/text
      2. feature_extractor  → 90-feature vector from stages
      3. _family_classify   → structured decision tree (or ML if available)
      4. _subtype_classify  → per-family fine type

    Args:
        sp_tree:  lxml element for the slide's p:spTree.
        slide_w:  Slide width in EMU (default SLIDE_CX).
        slide_h:  Slide height in EMU (default SLIDE_CY).

    Returns:
        TypeInference with fine_type, confidence, candidates, source, signals.
    """
    from scripts.element_classifier import get_stage_elements
    from scripts.feature_extractor import extract_slide_features

    stages, all_elems = get_stage_elements(sp_tree, slide_w, slide_h)

    if len(stages) < 2:
        return TypeInference(
            fine_type="horizontal_process", confidence=0.2,
            candidates=[], source="universal_fallback")

    stage_els = [s.element for s in stages]
    all_els = [e.element for e in all_elems]
    features = extract_slide_features(sp_tree, slide_w, slide_h,
                                      stage_els, all_els)

    # ML classifier (primary path when model available)
    ml_result = None
    try:
        from scripts.ml_classifier import (
            is_model_available, classify_geometry,
            family_to_fine_type,
        )
        if is_model_available():
            ml_result = classify_geometry(features)
    except Exception:
        pass

    # Rules-based family + subtype (always computed for validation)
    family, family_conf = _family_classify(features)
    fine_type = _subtype_classify(family, features)

    # Build candidates from fitness scores
    score_map = {
        "linear": features.get('linear_fitness_score', 0),
        "grid": features.get('grid_fitness_score', 0),
        "hierarchy": features.get('hier_fitness_score', 0),
        "radial": features.get('radial_fitness_score', 0),
        "network": features.get('net_fitness_score', 0),
    }
    candidates = sorted(score_map.items(), key=lambda x: -x[1])

    # ML override if available and confident
    source = "universal_rules"
    if ml_result is not None:
        ml_family = ml_result.label
        if ml_family == family or ml_result.confidence >= 0.70:
            try:
                fine_type = family_to_fine_type(ml_family)
                family_conf = ml_result.confidence
                source = "universal_ml"
            except Exception:
                pass

    return TypeInference(
        fine_type=fine_type,
        confidence=family_conf,
        candidates=candidates,
        source=source,
        signals=features,
    )


def _try_ml_classify(units, unit_elements, slide_w, slide_h,
                     structural_elements) -> Optional[TypeInference]:
    """Attempt ML classification. Returns None if model unavailable."""
    try:
        from scripts.ml_classifier import (
            is_model_available, classify_geometry,
            family_to_fine_type, family_to_axis,
        )
        if not is_model_available():
            return None

        from scripts.feature_extractor import extract_feature_vector
        features = extract_feature_vector(
            units, unit_elements, slide_w, slide_h, structural_elements)

        result = classify_geometry(features)

        fine_type = family_to_fine_type(result.label)
        candidates = [(family_to_fine_type(name), prob)
                      for name, prob in result.alternatives]

        return TypeInference(
            fine_type=fine_type,
            confidence=result.confidence,
            candidates=candidates,
            source=result.label,  # family name
        )
    except Exception:
        return None


def _extract_dominant_cluster(units, unit_elements):
    """Find the cleanest set of stage elements for classification.

    Searches all candidate groups — both flat area-clusters of the input
    units AND nested children of any grpSp element — and picks the one
    that looks most like an infographic's primary stage family.

    Scoring principle: a good stage group has
      (a) multiple structurally similar members   → homogeneity
      (b) visually significant size               → not icons/decoratives
      (c) enough members to form a layout pattern → count ≥ 2

    Combined score = count × homogeneity × avg_area.

    Returns (filtered_units, filtered_elements).
    """
    N = len(units)
    if N < 3 or len(unit_elements) != N:
        return units, unit_elements

    from layout_descriptor import _read_xfrm, UnitInfo

    # ── Collect all candidate groups ──
    # Each candidate is a list of (UnitInfo, lxml_element) pairs.
    candidates = []

    # Candidate source 1: area-based clusters of the flat input
    flat_clusters = _area_cluster_indices(units)
    for cluster_indices in flat_clusters:
        if len(cluster_indices) >= 2:
            grp = [(units[i], unit_elements[i]) for i in cluster_indices]
            candidates.append(grp)

    # Candidate source 2: nested children of OUTLIER grpSp elements only.
    # Only unpack elements that are much larger (>3× median area) than
    # their siblings — these are likely wrapper groups containing the
    # actual infographic, not stages themselves. Unpacking normal stages
    # would break the taper/layout signal.
    areas = sorted(u.cx * u.cy for u in units)
    median_area = areas[N // 2]
    for i in range(N):
        el = unit_elements[i]
        el_tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
        if el_tag != 'grpSp':
            continue
        unit_area = units[i].cx * units[i].cy
        if median_area > 0 and unit_area / median_area < 3.0:
            continue  # Not an outlier — don't unpack
        nested = _extract_nested_children(el)
        if len(nested) >= 2:
            candidates.append(nested)

    # Candidate source 3: the full input (baseline — what we already have)
    full = [(units[i], unit_elements[i]) for i in range(N)]
    candidates.append(full)

    # ── Score each candidate ──
    best_group = full
    best_score = -1.0

    for grp in candidates:
        score = _score_stage_group(grp)
        if score > best_score:
            best_score = score
            best_group = grp

    result_units = [pair[0] for pair in best_group]
    result_elements = [pair[1] for pair in best_group]
    return result_units, result_elements


def _area_cluster_indices(units):
    """Cluster unit indices by area using 2x ratio splits.

    Returns list of lists of indices (each list is one area cluster).
    """
    N = len(units)
    areas = [(i, units[i].cx * units[i].cy) for i in range(N)]
    areas.sort(key=lambda x: x[1])

    clusters = []
    current = [areas[0][0]]
    for k in range(1, len(areas)):
        prev_area = max(areas[k - 1][1], 1)
        if areas[k][1] / prev_area > 2.0:
            clusters.append(current)
            current = [areas[k][0]]
        else:
            current.append(areas[k][0])
    clusters.append(current)
    return clusters


def _extract_nested_children(grp_element):
    """Extract grpSp or sp children from a grpSp element as (UnitInfo, element) pairs.

    Looks for the dominant child tag (grpSp preferred, then sp). Skips
    metadata elements. Returns pairs suitable for scoring.
    """
    from layout_descriptor import _read_xfrm, UnitInfo

    children_by_tag = {}  # tag -> [(element, xfrm)]
    for child in grp_element:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag not in ('grpSp', 'sp'):
            continue
        xf = _read_xfrm(child, tag)
        if xf is None or xf['cx'] <= 0 or xf['cy'] <= 0:
            continue
        children_by_tag.setdefault(tag, []).append((child, xf))

    # Prefer grpSp children (stage groups), fall back to sp
    for tag in ('grpSp', 'sp'):
        items = children_by_tag.get(tag, [])
        if len(items) >= 2:
            result = []
            for idx, (el, xf) in enumerate(items):
                u = UnitInfo(
                    index=idx, role="body",
                    x=xf['x'], y=xf['y'], cx=xf['cx'], cy=xf['cy'],
                    ch_x=xf['ch_x'], ch_y=xf['ch_y'],
                    ch_cx=xf['ch_cx'], ch_cy=xf['ch_cy'],
                    child_count=len(list(el)),
                )
                result.append((u, el))
            return result
    return []


def _score_stage_group(group):
    """Score a candidate group of (UnitInfo, element) pairs as infographic stages.

    Designed to prefer *clean, structurally coherent* groups over larger
    contaminated groups.  Key design choices:

    - log2(count) caps the count contribution so 13 mixed elements can't
      dominate 4 clean nested stages on count alone.
    - homogeneity² penalises mixed groups exponentially: 0.5 homogeneity
      becomes 0.25 contribution instead of 0.5.
    - area_cv_bonus rewards groups whose members have similar sizes (real
      infographic stages vary by taper, but are rarely wildly different).
    - Minimum count 3 for size-consistency bonus to avoid 2-element flukes.

    Rejects:
    - Groups with < 2 elements
    - All-connector or all-thin-line groups
    """
    if len(group) < 2:
        return -1.0

    units = [pair[0] for pair in group]
    elements = [pair[1] for pair in group]
    count = len(group)

    # Reject connector-only groups (zero-height elements like cxnSp wrappers)
    if all(u.cy <= 0 or u.cx <= 0 for u in units):
        return -1.0
    # Reject if most elements have near-zero area in one dimension
    thin_count = sum(1 for u in units if min(u.cx, u.cy) < max(u.cx, u.cy) * 0.02)
    if thin_count > count * 0.5:
        return -1.0

    # ── Homogeneity via lightweight structural signature ──
    sigs = []
    for el in elements:
        tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
        n_children = 0
        for child in el:
            child_tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
            if child_tag in ('sp', 'grpSp', 'cxnSp', 'pic'):
                n_children += 1
        sigs.append((tag, n_children))

    from collections import Counter
    sig_counts = Counter(sigs)
    most_common_count = sig_counts.most_common(1)[0][1]
    homogeneity = most_common_count / count

    # ── Area significance ──
    areas = [u.cx * u.cy for u in units]
    avg_area = sum(areas) / count
    if avg_area <= 0:
        return -1.0
    area_score = math.log2(max(avg_area, 1))

    # ── Size-consistency bonus (low area CV = stage-like) ──
    area_cv_bonus = 1.0
    if count >= 3:
        mean_a = avg_area
        var_a = sum((a - mean_a) ** 2 for a in areas) / count
        std_a = var_a ** 0.5
        cv = std_a / mean_a if mean_a > 0 else 999
        # CV < 0.3 → bonus up to 1.5; CV > 1.0 → penalty down to 0.6
        area_cv_bonus = max(0.6, min(1.5, 1.5 - cv))

    # ── Combined score ──
    # log2(count) caps count contribution: log2(4)=2, log2(13)=3.7
    # homogeneity² punishes mixed groups hard
    # area_cv_bonus rewards uniform sizes (true stages)
    count_score = math.log2(max(count, 2))
    return count_score * (homogeneity ** 2) * area_score * area_cv_bonus


def _rules_classify(units, unit_elements, structural_elements,
                    preset_type, preset_conf) -> TypeInference:
    """Two-stage rules-based classification: family → subtype.

    Stage 1: _family_classify() — structured decision tree over feature vector
    Stage 2: _subtype_classify() — per-family rules (stubs for ML later)

    Applies dominant-cluster extraction before fitness computation to
    filter companion families, icons, and decorative elements that
    dilute geometric signals.
    """
    # ── Dominant-cluster extraction ──
    # Fitness functions need clean primary-family units. Icons, text labels,
    # and companion elements dilute PCA, circle-fit, and taper signals.
    # Cluster units by area, run fitness on the dominant cluster only.
    core_units, core_elements = _extract_dominant_cluster(units, unit_elements)

    centers = [(u.x + u.cx / 2.0, u.y + u.cy / 2.0) for u in core_units]
    N = len(centers)

    # Call fitness functions with return_signals=True to collect feature vector
    lin_result = _linear_fitness(core_units, centers, return_signals=True)
    grid_result = _grid_fitness(core_units, centers, return_signals=True)
    hier_result = _hierarchy_fitness(core_units, centers, return_signals=True)
    rad_result = _radial_fitness(core_units, centers, unit_elements=core_elements,
                                 return_signals=True)
    net_result = _network_fitness(core_units, centers, structural_elements,
                                  return_signals=True)

    # Normalize early-return tuples to FitnessResult
    if not isinstance(lin_result, FitnessResult):
        lin_result = FitnessResult(score=lin_result[0], fine_type=lin_result[1])
    if not isinstance(grid_result, FitnessResult):
        grid_result = FitnessResult(score=grid_result[0], fine_type=grid_result[1])
    if not isinstance(hier_result, FitnessResult):
        hier_result = FitnessResult(score=hier_result[0], fine_type=hier_result[1])
    if not isinstance(rad_result, FitnessResult):
        rad_result = FitnessResult(score=rad_result[0], fine_type=rad_result[1])
    if not isinstance(net_result, FitnessResult):
        net_result = FitnessResult(score=net_result[0], fine_type=net_result[1])

    # Merge all signals into one feature dict
    features = {}
    features.update(lin_result.signals)
    features.update(grid_result.signals)
    features.update(hier_result.signals)
    features.update(rad_result.signals)
    features.update(net_result.signals)

    # Add preset signals
    features['preset_confidence'] = preset_conf
    features['preset_type_hash'] = hash(preset_type) % 10000 if preset_type else 0

    # Structural corroboration: arc tiebreaker for radial
    rad_score = rad_result.score
    lin_score = lin_result.score
    if structural_elements and rad_score > 0 and lin_score > 0:
        gap = lin_score - rad_score
        if 0.0 < gap < 0.10:
            arc_count = _count_arc_elements(structural_elements)
            if arc_count >= 2:
                rad_score = min(1.0, rad_score + 0.10)
                features['radial_fitness_score'] = rad_score

    # Build candidates list (for backwards compatibility)
    candidates = []
    for res in (lin_result, grid_result, hier_result, rad_result, net_result):
        if res.score > 0:
            candidates.append((res.fine_type, res.score))
    if preset_type and preset_conf > 0:
        candidates.append((preset_type, preset_conf))
    candidates.sort(key=lambda x: x[1], reverse=True)

    # ── Stage 1: Family classification ──
    family, family_conf = _family_classify(features, preset_type)

    # ── Stage 2: Subtype classification ──
    fine_type = _subtype_classify(family, features)

    return TypeInference(
        fine_type=fine_type,
        confidence=family_conf,
        candidates=candidates,
        source=family,
        signals=features,
    )


# ---------------------------------------------------------------------------
# Preset → Family mapping
# ---------------------------------------------------------------------------

_PRESET_FAMILY_MAP = {
    "chevron_process": "linear", "arrow_process": "linear",
    "horizontal_process": "linear", "ribbon": "linear",
    "funnel": "taper", "frustum": "taper", "triangle": "taper",
    "pie": "radial", "donut_ring": "radial", "radial_hub_spoke": "radial",
    "flowchart": "hierarchy", "decision_tree": "hierarchy",
    "wave": "linear",
}


def _family_classify(features: Dict[str, float],
                     preset_type: str = "") -> Tuple[str, float]:
    """Stage 1: Classify into geometric family using structured decision tree.

    Returns (family_name, confidence).
    Family names: "linear", "taper", "radial", "grid", "hierarchy", "network", "misc".
    """
    # 1. High-confidence preset → family from map
    if features.get('preset_confidence', 0) >= 0.95 and preset_type:
        family = _PRESET_FAMILY_MAP.get(preset_type, "linear")
        return (family, features['preset_confidence'])

    rad_score = features.get('radial_fitness_score', 0)
    grid_score = features.get('grid_fitness_score', 0)
    hier_score = features.get('hier_fitness_score', 0)
    lin_score = features.get('linear_fitness_score', 0)
    net_conn = features.get('net_connectivity', 0)

    taper_spearman = abs(features.get('linear_taper_spearman', 0))
    has_strong_taper = lin_score > 0.5 and taper_spearman > 0.7

    # --- New universal features (from element_classifier + feature_extractor) ---
    sym_rot = features.get('symmetry_rotational', 0)
    env_ar = features.get('envelope_aspect_ratio', 1.0)
    ang_reg = features.get('radial_angular_regularity', 0)
    ang_cov = features.get('radial_angular_coverage', 0)
    ang_ent = features.get('angular_entropy', 0)
    n_units = features.get('n_units', 0)

    # 2. Radial with convergence point evidence (strong custGeom signal)
    if (rad_score > 0.6 and not has_strong_taper and
            (features.get('radial_sig_bonus', 0) > 0 or
             features.get('radial_convergence_bonus', 0) > 0)):
        return ("radial", min(1.0, rad_score))

    # 2b. Radial via rotational symmetry (universal signal).
    # High rotational symmetry + roughly square envelope = radial layout.
    if (sym_rot >= 0.85 and 0.7 <= env_ar <= 1.4
            and ang_cov >= 0.5 and not has_strong_taper):
        conf = min(1.0, 0.5 * rad_score + 0.3 * sym_rot + 0.2 * ang_cov)
        return ("radial", conf)

    # 3. Taper: strong monotonic size change beats ambiguous radial/grid
    if has_strong_taper:
        return ("taper", lin_score)

    # 4. Radial with strong coverage (no taper to confuse it)
    if rad_score > 0.7 and ang_cov > 0.5:
        return ("radial", min(1.0, rad_score))

    # 4b. Moderate radial + high angular regularity
    if rad_score > 0.5 and ang_reg > 0.7 and sym_rot > 0.7:
        return ("radial", min(1.0, rad_score + 0.1))

    # 5. Grid: good coverage and at least 2×2
    if (grid_score > 0.7 and
            features.get('grid_n_cols', 0) >= 2 and
            features.get('grid_n_rows', 0) >= 2):
        # Guard: don't classify as grid if strong radial symmetry
        if sym_rot < 0.85 or env_ar > 1.4 or env_ar < 0.7:
            return ("grid", grid_score)

    # 6. Hierarchy: clear branching structure
    if (hier_score > 0.5 and
            features.get('hier_max_branching', 0) >= 3 and
            features.get('hier_n_layers', 0) >= 3):
        return ("hierarchy", hier_score)

    # 7. Network: high connectivity
    if net_conn > 0.5:
        return ("network", features.get('net_fitness_score', 0.5))

    # 8. Argmax fallback over 5 fitness scores, with symmetry adjustment
    score_map = {
        "linear": lin_score,
        "grid": grid_score,
        "hierarchy": hier_score,
        "radial": rad_score,
        "network": features.get('net_fitness_score', 0),
    }
    # Boost radial in argmax if rotational symmetry is high
    if sym_rot >= 0.80 and 0.7 <= env_ar <= 1.4:
        score_map["radial"] = score_map["radial"] + 0.3 * sym_rot

    best_family = max(score_map, key=score_map.get)
    best_score = score_map[best_family]

    if best_score > 0:
        return (best_family, best_score)

    return ("misc", 0.3)


def _subtype_classify(family: str, features: Dict[str, float]) -> str:
    """Stage 2: Per-family subtype classification (rule stubs, ML override hook).

    Returns fine_type string.
    """
    # ML override hook — try trained subtype model first
    try:
        from scripts.ml_classifier import classify_subtype
        ml_type = classify_subtype(family, features)
        if ml_type:
            return ml_type
    except (ImportError, Exception):
        pass

    if family == "linear":
        spine_h = features.get('linear_spine_fitness_h', 0)
        spine_v = features.get('linear_spine_fitness_v', 0)
        return "horizontal_process" if spine_h > spine_v else "list"

    if family == "taper":
        spearman = features.get('linear_taper_spearman', 0)
        if spearman < -0.7:
            return "funnel"
        elif spearman > 0.7:
            return "pyramid"
        return "funnel"

    if family == "radial":
        return "cycle_circular_arrows"

    if family == "grid":
        n_cols = features.get('grid_n_cols', 0)
        n_rows = features.get('grid_n_rows', 0)
        if n_cols == 2 and n_rows == 2:
            return "quadrant"
        return "matrix"

    if family == "hierarchy":
        branching = features.get('hier_max_branching', 0)
        if branching <= 3:
            return "org_chart"
        return "hierarchy"

    if family == "network":
        return "network"

    return "custom_freeform"


def _count_arc_elements(elements) -> int:
    """Count structural elements that contain arc-like geometry.

    Looks for custGeom shapes with arcTo commands or cubicBezTo sequences
    that form curved paths — evidence of radial connectors (arcs, rings).
    """
    arc_count = 0
    ns_a = NS['a']
    for elem in elements:
        tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
        if tag == 'sp':
            sp_pr = elem.find('{%s}spPr' % ns_a)
            if sp_pr is None:
                sp_pr = elem.find('{%s}spPr' % NS['p'])
            if sp_pr is None:
                continue
            cust_geom = sp_pr.find('{%s}custGeom' % ns_a)
            if cust_geom is None:
                continue
            # Check for arcTo or multiple cubicBezTo (curved path)
            path_lst = cust_geom.find('{%s}pathLst' % ns_a)
            if path_lst is None:
                continue
            has_arc = False
            bezier_count = 0
            for path_el in path_lst:
                for cmd in path_el:
                    cmd_tag = cmd.tag.split('}')[-1] if '}' in cmd.tag else cmd.tag
                    if cmd_tag == 'arcTo':
                        has_arc = True
                        break
                    elif cmd_tag == 'cubicBezTo':
                        bezier_count += 1
                if has_arc:
                    break
            if has_arc or bezier_count >= 3:
                arc_count += 1
        # Recurse into groups
        elif tag == 'grpSp':
            for child in elem:
                child_tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                if child_tag == 'sp':
                    arc_count += _count_arc_elements([child])
    return arc_count


# ---------------------------------------------------------------------------
# Fitness Functions — continuous scoring, no hard gates
# ---------------------------------------------------------------------------

def _linear_fitness(units, centers, return_signals=False):
    """How well do unit positions fit a line?

    Uses a dual approach:
    1. PCA eigenvalue ratio for dominant-axis strength (standard)
    2. Spine-based detection for perspective-distorted layouts (funnels)

    The spine approach uses the midline of each unit's horizontal span
    instead of raw centroids, which survives zigzag perspective distortion.
    Taper detection checks BOTH axes to catch funnels regardless of PCA
    direction.

    Returns (fitness_score, fine_type) or FitnessResult if return_signals=True.
    """
    N = len(centers)
    if N < 2:
        return (0.0, "horizontal_process")

    # --- PCA-based linear fitness ---
    mx = sum(c[0] for c in centers) / N
    my = sum(c[1] for c in centers) / N

    cxx = sum((c[0] - mx) ** 2 for c in centers) / N
    cyy = sum((c[1] - my) ** 2 for c in centers) / N
    cxy = sum((c[0] - mx) * (c[1] - my) for c in centers) / N

    trace = cxx + cyy
    det = cxx * cyy - cxy * cxy
    disc = max(0.0, trace * trace / 4.0 - det)
    sqrt_disc = math.sqrt(disc)
    lambda1 = trace / 2.0 + sqrt_disc
    lambda2 = trace / 2.0 - sqrt_disc

    if lambda1 <= 0:
        return (0.0, "horizontal_process")
    pca_ratio = lambda1 / (lambda1 + lambda2) if (lambda1 + lambda2) > 0 else 0.5

    # --- Spine-based fitness (handles zigzag perspective) ---
    # Compute midline of each unit's horizontal span (not centroid)
    midlines = [(u.x + u.cx / 2.0) for u in units]
    widths = [u.cx for u in units]
    avg_width = sum(widths) / N

    # Spine deviation: std(midline) / mean(width)
    # Low value = units share a common vertical spine despite centroid zigzag
    mid_mean = sum(midlines) / N
    mid_std = math.sqrt(sum((m - mid_mean) ** 2 for m in midlines) / N)
    spine_deviation = mid_std / avg_width if avg_width > 0 else 1.0

    # Span overlap: do adjacent units overlap in X when sorted by Y?
    by_y = sorted(units, key=lambda u: u.y)
    overlap_ratios = []
    for i in range(len(by_y) - 1):
        u_a, u_b = by_y[i], by_y[i + 1]
        x_min_a, x_max_a = u_a.x, u_a.x + u_a.cx
        x_min_b, x_max_b = u_b.x, u_b.x + u_b.cx
        overlap = max(0, min(x_max_a, x_max_b) - max(x_min_a, x_min_b))
        smaller_w = min(u_a.cx, u_b.cx)
        if smaller_w > 0:
            overlap_ratios.append(overlap / smaller_w)
        else:
            overlap_ratios.append(0.0)

    avg_overlap = sum(overlap_ratios) / len(overlap_ratios) if overlap_ratios else 0.0

    # Spine fitness: high overlap + low deviation = strong spine
    spine_fitness = 0.0
    if spine_deviation < 0.5 and avg_overlap > 0.3:
        spine_fitness = (1.0 - spine_deviation) * 0.5 + min(1.0, avg_overlap) * 0.5

    # Also check horizontal spine (for horizontal layouts)
    mid_y = [(u.y + u.cy / 2.0) for u in units]
    heights = [u.cy for u in units]
    avg_height = sum(heights) / N
    mid_y_mean = sum(mid_y) / N
    mid_y_std = math.sqrt(sum((m - mid_y_mean) ** 2 for m in mid_y) / N)
    spine_dev_h = mid_y_std / avg_height if avg_height > 0 else 1.0

    by_x = sorted(units, key=lambda u: u.x)
    overlap_h = []
    for i in range(len(by_x) - 1):
        u_a, u_b = by_x[i], by_x[i + 1]
        y_min_a, y_max_a = u_a.y, u_a.y + u_a.cy
        y_min_b, y_max_b = u_b.y, u_b.y + u_b.cy
        ov = max(0, min(y_max_a, y_max_b) - max(y_min_a, y_min_b))
        smaller_h = min(u_a.cy, u_b.cy)
        if smaller_h > 0:
            overlap_h.append(ov / smaller_h)
        else:
            overlap_h.append(0.0)
    avg_overlap_h = sum(overlap_h) / len(overlap_h) if overlap_h else 0.0

    spine_fitness_h = 0.0
    if spine_dev_h < 0.5 and avg_overlap_h > 0.3:
        spine_fitness_h = (1.0 - spine_dev_h) * 0.5 + min(1.0, avg_overlap_h) * 0.5

    # Use the BETTER of PCA-based or spine-based fitness
    # PCA collinearity (original approach)
    if abs(cxy) < 1e-6:
        if cxx >= cyy:
            dx, dy = 1.0, 0.0
        else:
            dx, dy = 0.0, 1.0
    else:
        dx = lambda1 - cyy
        dy = cxy
        mag = math.sqrt(dx * dx + dy * dy)
        if mag > 0:
            dx /= mag
            dy /= mag

    perp_dists = [abs(-dy * (c[0] - mx) + dx * (c[1] - my)) for c in centers]
    avg_perp = sum(perp_dists) / N
    proj = [dx * (c[0] - mx) + dy * (c[1] - my) for c in centers]
    axis_spread = max(proj) - min(proj) if proj else 1.0
    collinearity = 1.0 - min(1.0, avg_perp / max(axis_spread, 1.0))

    pca_fitness = 0.6 * pca_ratio + 0.4 * collinearity

    # Take the best of PCA or spine approach
    fitness = max(pca_fitness, spine_fitness, spine_fitness_h)

    # --- Determine direction ---
    # Use spine to decide direction when PCA is confused by zigzag
    is_vertical_spine = spine_fitness > spine_fitness_h
    is_horizontal = cxx >= cyy
    if spine_fitness > pca_fitness or spine_fitness_h > pca_fitness:
        # Spine won — use spine direction
        is_horizontal = not is_vertical_spine

    # --- Taper detection: check BOTH axes ---
    fine_type = "horizontal_process" if is_horizontal else "list"
    taper_found = False
    if N >= 3:
        # Try vertical progression: widths sorted by Y
        widths_by_y = [u.cx for u in by_y]
        if _is_monotonic_with_variation(widths_by_y):
            taper_found = True
            fine_type = "funnel" if widths_by_y[0] > widths_by_y[-1] else "pyramid"

        # Try horizontal progression: heights sorted by X
        if not taper_found:
            heights_by_x = [u.cy for u in by_x]
            if _is_monotonic_with_variation(heights_by_x):
                taper_found = True
                fine_type = "funnel"

        if taper_found:
            fitness = min(1.0, fitness + 0.05)

    result = (round(fitness, 4), fine_type)
    if not return_signals:
        return result

    # Compute Spearman taper correlation
    taper_spearman = 0.0
    taper_axis = 0  # 0=none, 1=x-taper, 2=y-taper
    if N >= 3:
        widths_by_y = [u.cx for u in by_y]
        rho_y = _spearman_rho(widths_by_y)
        heights_by_x = [u.cy for u in by_x]
        rho_x = _spearman_rho(heights_by_x)
        if abs(rho_y) > abs(rho_x):
            taper_spearman = rho_y
            taper_axis = 2 if abs(rho_y) >= 0.7 else 0
        else:
            taper_spearman = rho_x
            taper_axis = 1 if abs(rho_x) >= 0.7 else 0

    # Bimodal check
    is_bimodal = False
    if N >= 4:
        all_sizes = sorted(u.cx * u.cy for u in units)
        size_range = all_sizes[-1] - all_sizes[0]
        if size_range > 0:
            gaps = [all_sizes[i + 1] - all_sizes[i] for i in range(N - 1)]
            if max(gaps) > size_range * 0.6:
                is_bimodal = True

    return FitnessResult(
        score=result[0], fine_type=result[1],
        signals={
            'linear_pca_ratio': round(pca_ratio, 4),
            'linear_spine_fitness_v': round(spine_fitness, 4),
            'linear_spine_fitness_h': round(spine_fitness_h, 4),
            'linear_taper_spearman': round(taper_spearman, 4),
            'linear_taper_axis': taper_axis,
            'linear_is_bimodal': 1.0 if is_bimodal else 0.0,
            'linear_fitness_score': result[0],
        })


def _spearman_rho(values):
    """Compute Spearman rank correlation of values with their index."""
    N = len(values)
    if N < 3:
        return 0.0
    indexed = sorted(range(N), key=lambda i: values[i])
    rank_map = [0] * N
    for rank, idx in enumerate(indexed):
        rank_map[idx] = rank
    mean_rank = (N - 1) / 2.0
    mean_idx = (N - 1) / 2.0
    num = sum((rank_map[i] - mean_rank) * (i - mean_idx) for i in range(N))
    den_r = math.sqrt(sum((rank_map[i] - mean_rank) ** 2 for i in range(N)))
    den_i = math.sqrt(sum((i - mean_idx) ** 2 for i in range(N)))
    if den_r * den_i == 0:
        return 0.0
    return num / (den_r * den_i)


def _grid_fitness(units, centers, return_signals=False):
    """How well do unit positions fill a rows x columns grid?

    Buckets X and Y positions, checks alignment variance within
    rows/columns, and computes a rectangularity score.

    Returns (fitness_score, fine_type) or FitnessResult if return_signals=True.
    """
    N = len(centers)
    if N < 4:
        return (0.0, "matrix")

    # Bucket X positions into columns
    xs = sorted(c[0] for c in centers)
    x_buckets = _bucket_positions(xs, 300000)
    n_cols = len(x_buckets)

    # Bucket Y positions into rows
    ys = sorted(c[1] for c in centers)
    y_buckets = _bucket_positions(ys, 300000)
    n_rows = len(y_buckets)

    if n_cols < 2 or n_rows < 2:
        return (0.0, "matrix")

    # Rectangularity: how well does rows × cols explain N
    product = n_cols * n_rows
    coverage = 1.0 - abs(product - N) / max(product, N)

    # Alignment variance: how well do units align within their row/col
    # Assign each center to nearest row and column
    col_assign = []
    row_assign = []
    for cx, cy in centers:
        col_idx = min(range(n_cols), key=lambda i: abs(cx - x_buckets[i]))
        row_idx = min(range(n_rows), key=lambda i: abs(cy - y_buckets[i]))
        col_assign.append(col_idx)
        row_assign.append(row_idx)

    # Within-column X variance (should be low for a good grid)
    col_groups: Dict[int, List[float]] = {}
    for i, ci in enumerate(col_assign):
        col_groups.setdefault(ci, []).append(centers[i][0])
    col_vars = []
    for vals in col_groups.values():
        if len(vals) >= 2:
            mean_v = sum(vals) / len(vals)
            var_v = sum((v - mean_v) ** 2 for v in vals) / len(vals)
            col_vars.append(var_v)
    # Within-row Y variance
    row_groups: Dict[int, List[float]] = {}
    for i, ri in enumerate(row_assign):
        row_groups.setdefault(ri, []).append(centers[i][1])
    row_vars = []
    for vals in row_groups.values():
        if len(vals) >= 2:
            mean_v = sum(vals) / len(vals)
            var_v = sum((v - mean_v) ** 2 for v in vals) / len(vals)
            row_vars.append(var_v)

    # Alignment quality: low variance = good alignment
    # Normalize by average unit size squared
    avg_size = sum(u.cx + u.cy for u in units) / (2.0 * N)
    norm = avg_size * avg_size if avg_size > 0 else 1.0
    avg_col_var = (sum(col_vars) / len(col_vars) / norm) if col_vars else 0.0
    avg_row_var = (sum(row_vars) / len(row_vars) / norm) if row_vars else 0.0
    alignment = 1.0 - min(1.0, (avg_col_var + avg_row_var) / 2.0)

    fitness = 0.5 * coverage + 0.5 * alignment

    result = (round(fitness, 4), "matrix")
    if not return_signals:
        return result

    # Grid aspect ratio
    xs_all = [c[0] for c in centers]
    ys_all = [c[1] for c in centers]
    grid_w = max(xs_all) - min(xs_all) if xs_all else 1
    grid_h = max(ys_all) - min(ys_all) if ys_all else 1
    grid_ar = grid_w / grid_h if grid_h > 0 else 1.0

    return FitnessResult(
        score=result[0], fine_type=result[1],
        signals={
            'grid_n_cols': n_cols,
            'grid_n_rows': n_rows,
            'grid_coverage': round(coverage, 4),
            'grid_alignment_score': round(alignment, 4),
            'grid_fitness_score': result[0],
            'grid_aspect_ratio': round(grid_ar, 4),
        })


def _hierarchy_fitness(units, centers, return_signals=False):
    """How well do units form a hierarchical tree/pyramid structure?

    Checks for:
    - Distinct horizontal layers (Y-position clustering)
    - Multiple units per layer (branching)
    - Parent-child X-alignment (children within parent span)
    - Width progression: layer X-span monotonically increases/decreases (Phase 19)
    - Level separation uniformity: Y-gaps between layers are consistent (Phase 19)
    - Nesting depth: bonus if units are groups with nested children (Phase 19)

    Returns (fitness_score, fine_type) or FitnessResult if return_signals=True.
    """
    N = len(centers)
    if N < 3:
        return (0.0, "pyramid")

    # Cluster Y positions into layers
    ys = sorted(set(c[1] for c in centers))
    y_layers = _bucket_positions(ys, 300000)
    n_layers = len(y_layers)

    if n_layers < 2:
        return (0.0, "pyramid")

    # Assign each center to a layer
    layer_members: Dict[int, List[Tuple[float, float]]] = {}
    for cx, cy in centers:
        layer_idx = min(range(n_layers), key=lambda i: abs(cy - y_layers[i]))
        layer_members.setdefault(layer_idx, []).append((cx, cy))

    # Layer count score: hierarchy needs distinct levels
    layer_score = min(1.0, n_layers / 4.0)  # 4+ layers = full score

    # Branching: at least one layer must have >1 unit
    layer_counts = [len(members) for members in layer_members.values()]
    has_branching = any(c > 1 for c in layer_counts)
    if not has_branching:
        return (0.0, "pyramid")  # Single unit per layer = linear, not hierarchy

    # Sort layers by Y position (top to bottom)
    sorted_layers = sorted(layer_members.keys())
    sorted_counts = [len(layer_members[k]) for k in sorted_layers]

    # Branching regularity: do layer counts increase or follow a pattern?
    branch_score = 0.0
    if len(sorted_counts) >= 2:
        if sorted_counts[0] <= 2 and max(sorted_counts) > sorted_counts[0]:
            branch_score = 0.8
        count_variance = max(sorted_counts) - min(sorted_counts)
        if count_variance > 0:
            branch_score = max(branch_score, 0.5)

    # Parent-child alignment: children should be within parent X-span
    alignment_score = 0.5  # default moderate
    if len(sorted_layers) >= 2:
        aligned = 0
        total_checks = 0
        for li in range(len(sorted_layers) - 1):
            parent_layer = layer_members[sorted_layers[li]]
            child_layer = layer_members[sorted_layers[li + 1]]
            parent_min_x = min(p[0] for p in parent_layer)
            parent_max_x = max(p[0] for p in parent_layer)
            parent_span = parent_max_x - parent_min_x
            margin = max(parent_span * 0.3, 500000)
            for child in child_layer:
                total_checks += 1
                if parent_min_x - margin <= child[0] <= parent_max_x + margin:
                    aligned += 1
        if total_checks > 0:
            alignment_score = aligned / total_checks

    # Phase 19: Width progression — does layer X-span monotonically change?
    width_progression = 0.0
    if len(sorted_layers) >= 2:
        layer_spans = []
        for k in sorted_layers:
            xs = [m[0] for m in layer_members[k]]
            span = max(xs) - min(xs) if len(xs) > 1 else (units[0].cx if units else 500000)
            layer_spans.append(span)
        # Check monotonic increase or decrease
        increasing = all(layer_spans[i] <= layer_spans[i + 1] * 1.1
                         for i in range(len(layer_spans) - 1))
        decreasing = all(layer_spans[i] * 1.1 >= layer_spans[i + 1]
                         for i in range(len(layer_spans) - 1))
        if increasing or decreasing:
            # Measure how strong the progression is
            if len(layer_spans) >= 2 and max(layer_spans) > 0:
                ratio = min(layer_spans) / max(layer_spans)
                width_progression = 1.0 - ratio  # bigger difference = stronger signal
            else:
                width_progression = 0.5

    # Phase 19: Level separation uniformity — Y-gaps between layers
    level_uniformity = 0.5
    if len(sorted_layers) >= 3:
        y_gaps = []
        for i in range(len(sorted_layers) - 1):
            gap = y_layers[sorted_layers[i + 1]] - y_layers[sorted_layers[i]]
            y_gaps.append(gap)
        mean_gap = sum(y_gaps) / len(y_gaps)
        if mean_gap > 0:
            gap_var = sum((g - mean_gap) ** 2 for g in y_gaps) / len(y_gaps)
            gap_cv = math.sqrt(gap_var) / mean_gap
            level_uniformity = max(0.0, 1.0 - gap_cv * 2.0)

    # Phase 19: Nesting depth bonus — groups with nested children
    nesting_bonus = 0.0
    if units:
        nested_count = sum(1 for u in units if hasattr(u, 'n_children') and u.n_children > 2)
        if nested_count > 0:
            nesting_bonus = min(1.0, nested_count / N)

    # Combine scores (renormalized to include new Phase 19 components)
    fitness = (0.20 * layer_score + 0.25 * branch_score + 0.20 * alignment_score
               + 0.15 * width_progression + 0.10 * level_uniformity
               + 0.10 * nesting_bonus)

    # Determine sub-type based on branching pattern
    fine_type = "hierarchy"
    if sorted_counts[0] == 1 and all(c >= sorted_counts[i]
                                      for i, c in enumerate(sorted_counts[1:], 1)
                                      if i < len(sorted_counts)):
        # Single root expanding downward — classic tree/org chart
        if max(sorted_counts) <= 3:
            fine_type = "org_chart"
        else:
            fine_type = "pyramid"
    elif sorted_counts[-1] == 1 and sorted_counts[0] > 1:
        # Inverted: wide top, single bottom
        fine_type = "pyramid"
    elif max(sorted_counts) > 4:
        fine_type = "tree"

    result = (round(fitness, 4), fine_type)
    if not return_signals:
        return result

    return FitnessResult(
        score=result[0], fine_type=result[1],
        signals={
            'hier_n_layers': n_layers,
            'hier_max_branching': max(layer_counts) if layer_counts else 0,
            'hier_branch_score': round(branch_score, 4),
            'hier_alignment_score': round(alignment_score, 4),
            'hier_width_progression': round(width_progression, 4),
            'hier_level_uniformity': round(level_uniformity, 4),
            'hier_fitness_score': result[0],
        })


def _radial_fitness(units, centers, unit_elements=None, return_signals=False):
    """How well do unit positions fit a circle around a common center?

    Uses circle fit (Kåsa algebraic method for 3+ points, or midpoint
    for 2 points).  Fitness is based on radius consistency (low CV),
    angular distribution, and Convergence Point signals.

    Convergence Point Model (3 tiers):
      Tier 1 — Path Signature Homogeneity: bonus if units share custGeom signature
      Tier 2 — Vertex Convergence: bonus if inner vertices cluster at center
      Tier 3 — Orbital Non-Occupation: bonus if center is not a stage

    Returns (fitness_score, fine_type) or FitnessResult if return_signals=True.
    """
    N = len(centers)
    if N < 2:
        return (0.0, "cycle_circular_arrows")

    # --- Step 1: Estimate center using circle fit ---
    # For N >= 3, use Kåsa algebraic circle fit
    # For N == 2, use midpoint
    if N == 2:
        fit_cx = (centers[0][0] + centers[1][0]) / 2.0
        fit_cy = (centers[0][1] + centers[1][1]) / 2.0
    else:
        # Kåsa method: solve A·[Cx, Cy, D]^T = b
        # where Ai = [2xi, 2yi, 1], bi = xi² + yi²
        # Then R = sqrt(Cx² + Cy² + D)
        sx = sum(c[0] for c in centers)
        sy = sum(c[1] for c in centers)
        sxx = sum(c[0] * c[0] for c in centers)
        syy = sum(c[1] * c[1] for c in centers)
        sxy = sum(c[0] * c[1] for c in centers)
        sx2y2 = sum(c[0] * c[0] + c[1] * c[1] for c in centers)

        # Build normal equations for least-squares
        # [sum(4xi²)   sum(4xi·yi)  sum(2xi) ] [Cx]   [sum(2xi·(xi²+yi²))]
        # [sum(4xi·yi) sum(4yi²)    sum(2yi) ] [Cy] = [sum(2yi·(xi²+yi²))]
        # [sum(2xi)    sum(2yi)      N        ] [D ]   [sum(xi²+yi²)       ]
        A00 = 4.0 * sxx
        A01 = 4.0 * sxy
        A02 = 2.0 * sx
        A10 = 4.0 * sxy
        A11 = 4.0 * syy
        A12 = 2.0 * sy
        A20 = 2.0 * sx
        A21 = 2.0 * sy
        A22 = float(N)

        b0 = sum(2.0 * c[0] * (c[0] * c[0] + c[1] * c[1]) for c in centers)
        b1 = sum(2.0 * c[1] * (c[0] * c[0] + c[1] * c[1]) for c in centers)
        b2 = sx2y2

        # Solve 3x3 system using Cramer's rule
        det_A = (A00 * (A11 * A22 - A12 * A21)
                 - A01 * (A10 * A22 - A12 * A20)
                 + A02 * (A10 * A21 - A11 * A20))

        if abs(det_A) < 1e-10:
            # Degenerate — fall back to centroid
            fit_cx = sx / N
            fit_cy = sy / N
        else:
            fit_cx = ((b0 * (A11 * A22 - A12 * A21)
                        - A01 * (b1 * A22 - A12 * b2)
                        + A02 * (b1 * A21 - A11 * b2)) / det_A)
            fit_cy = ((A00 * (b1 * A22 - A12 * b2)
                        - b0 * (A10 * A22 - A12 * A20)
                        + A02 * (A10 * b2 - b1 * A20)) / det_A)

    # --- Step 2: Compute radii and their consistency ---
    radii = [math.sqrt((c[0] - fit_cx) ** 2 + (c[1] - fit_cy) ** 2)
             for c in centers]
    mean_r = sum(radii) / N
    if mean_r < 100:
        # All points are at the same spot — not radial
        return (0.0, "cycle_circular_arrows")

    # Coefficient of variation of radii (lower = better circle fit)
    variance = sum((r - mean_r) ** 2 for r in radii) / N
    std_r = math.sqrt(variance)
    cv = std_r / mean_r  # 0 = perfect circle

    radius_fitness = max(0.0, 1.0 - cv * 2.0)  # CV=0 → 1.0, CV=0.5 → 0.0

    # --- Step 3: Angular distribution ---
    angles = [math.atan2(c[1] - fit_cy, c[0] - fit_cx) for c in centers]
    sorted_angles = sorted(angles)

    # Angular coverage: what fraction of the circle is spanned?
    # Handle wraparound correctly
    if N >= 2:
        gaps = []
        for i in range(N - 1):
            gaps.append(sorted_angles[i + 1] - sorted_angles[i])
        # Wraparound gap
        gaps.append(2.0 * math.pi + sorted_angles[0] - sorted_angles[-1])
        max_gap = max(gaps)
        # Coverage = 1 - (max_gap / 2π).  Full circle = low max_gap.
        coverage = 1.0 - max_gap / (2.0 * math.pi)
    else:
        coverage = 0.0

    # Angular spacing regularity
    expected_gap = 2.0 * math.pi / N
    if N >= 3 and gaps:
        gap_variance = sum((g - expected_gap) ** 2 for g in gaps) / len(gaps)
        gap_std = math.sqrt(gap_variance)
        gap_regularity = max(0.0, 1.0 - gap_std / expected_gap)
    else:
        gap_regularity = 0.5

    # Angular fitness: coverage matters more than perfect regularity
    angular_fitness = 0.6 * coverage + 0.4 * gap_regularity

    # --- Step 4: Compare to linear fit ---
    # If points fit a line much better than a circle, penalize radial
    # Quick linear check: PCA ratio
    mx = sum(c[0] for c in centers) / N
    my = sum(c[1] for c in centers) / N
    cxx = sum((c[0] - mx) ** 2 for c in centers) / N
    cyy = sum((c[1] - my) ** 2 for c in centers) / N
    cxy = sum((c[0] - mx) * (c[1] - my) for c in centers) / N
    trace = cxx + cyy
    det = cxx * cyy - cxy * cxy
    disc = max(0.0, trace * trace / 4.0 - det)
    sqrt_disc = math.sqrt(disc)
    lambda1 = trace / 2.0 + sqrt_disc
    lambda2 = trace / 2.0 - sqrt_disc
    pca_ratio = lambda1 / (lambda1 + lambda2) if (lambda1 + lambda2) > 0 else 0.5

    # If strongly linear (pca_ratio > 0.95), reduce radial fitness
    linear_penalty = max(0.0, (pca_ratio - 0.90) * 5.0) if pca_ratio > 0.90 else 0.0

    # --- Step 5: Convergence Point signals ---
    sig_bonus = 0.0
    convergence_bonus = 0.0
    orbital_bonus = 0.0

    if unit_elements is not None and len(unit_elements) == N:
        NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
        import hashlib

        # Tier 1: Path Signature Homogeneity
        # Only applies to top-level sp elements with their OWN custGeom.
        # Do NOT search recursively into grpSp children — a group containing
        # freeform shapes is not itself a freeform stage.
        sigs = []
        for el in unit_elements:
            el_tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
            if el_tag != 'sp':
                sigs.append(None)
                continue
            cg = el.find('.//{%s}custGeom' % NS_A)
            if cg is None:
                sigs.append(None)
                continue
            pl = cg.find('{%s}pathLst' % NS_A)
            if pl is None:
                sigs.append(None)
                continue
            parts = []
            for path_el in pl.findall('{%s}path' % NS_A):
                for child in path_el:
                    cmd = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                    n_pts = len(child.findall('{%s}pt' % NS_A))
                    parts.append(f'{cmd}:{n_pts}')
            sig_str = '|'.join(parts) if parts else None
            sigs.append(hashlib.md5(sig_str.encode()).hexdigest()[:8]
                        if sig_str else None)

        valid_sigs = [s for s in sigs if s is not None]
        if valid_sigs:
            from collections import Counter
            sig_counts = Counter(valid_sigs)
            most_common_count = sig_counts.most_common(1)[0][1]
            ratio = most_common_count / N
            if ratio >= 1.0:
                sig_bonus = 0.20  # All units share the same custGeom signature
            elif ratio >= 0.75:
                sig_bonus = 0.10

        # Tier 2: Vertex Convergence — inner vertices cluster at fitted center
        # Only applies to sp elements (not grpSp) — same guard as Tier 1.
        if valid_sigs and mean_r > 0:
            inner_dists = []
            for i, el in enumerate(unit_elements):
                el_tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
                if el_tag != 'sp':
                    continue
                cg = el.find('.//{%s}custGeom' % NS_A)
                if cg is None:
                    continue
                pl = cg.find('{%s}pathLst' % NS_A)
                if pl is None:
                    continue
                # Get shape transform for coordinate mapping
                xfrm = el.find('.//{%s}xfrm' % NS_A)
                if xfrm is None:
                    continue
                off = xfrm.find('{%s}off' % NS_A)
                ext = xfrm.find('{%s}ext' % NS_A)
                if off is None or ext is None:
                    continue
                sh_x = int(off.get('x', 0))
                sh_y = int(off.get('y', 0))
                sh_cx = int(ext.get('cx', 0))
                sh_cy = int(ext.get('cy', 0))

                min_r = float('inf')
                for path_el in pl.findall('{%s}path' % NS_A):
                    pw = int(path_el.get('w', str(sh_cx))) or sh_cx
                    ph = int(path_el.get('h', str(sh_cy))) or sh_cy
                    for cmd_tag in ('moveTo', 'lnTo', 'cubicBezTo', 'quadBezTo'):
                        for cmd in path_el.findall('{%s}%s' % (NS_A, cmd_tag)):
                            for pt in cmd.findall('{%s}pt' % NS_A):
                                px = int(pt.get('x', 0))
                                py = int(pt.get('y', 0))
                                sx = sh_x + (px / pw) * sh_cx if pw else sh_x
                                sy = sh_y + (py / ph) * sh_cy if ph else sh_y
                                r = math.hypot(sx - fit_cx, sy - fit_cy)
                                if r < min_r:
                                    min_r = r
                if min_r < float('inf'):
                    inner_dists.append(min_r)

            if len(inner_dists) >= 3:
                max_inner = max(inner_dists)
                inner_spread = max_inner / mean_r if mean_r > 0 else 1.0
                if inner_spread < 0.3:
                    convergence_bonus = 0.15

    # Tier 3: Orbital Non-Occupation — center is not near any unit
    # Only fires when Tier 1 or 2 already provided custGeom evidence,
    # otherwise it false-positives on zigzag funnels.
    if (sig_bonus > 0 or convergence_bonus > 0) and mean_r > 0 and radii:
        min_dist_to_center = min(radii)
        if min_dist_to_center > mean_r * 0.3:
            orbital_bonus = 0.10

    # --- Final score ---
    # NOTE: Do NOT cap at 1.0 — convergence point bonuses intentionally
    # push radial above the natural 1.0 ceiling of other fitness functions
    # so that radial wins tiebreaks against grid (a 2×2 radial and a 2×2
    # grid both score 1.0 on positional metrics alone).
    fitness = ((0.5 * radius_fitness + 0.5 * angular_fitness)
               + sig_bonus + convergence_bonus + orbital_bonus
               - linear_penalty * 0.3)
    fitness = max(0.0, fitness)

    # Sub-type refinement (all map to radial axis)
    fine_type = "cycle_circular_arrows"
    if coverage < 0.5:
        fine_type = "cycle_circular_arrows"  # partial arc, still radial

    result = (round(fitness, 4), fine_type)
    if not return_signals:
        return result

    return FitnessResult(
        score=result[0], fine_type=result[1],
        signals={
            'radial_r_cv': round(cv, 4),
            'radial_gap_cv': round((math.sqrt(sum((g - (2 * math.pi / N)) ** 2
                                    for g in gaps) / len(gaps)) / (2 * math.pi / N))
                                   if N >= 3 and gaps else 0.0, 4),
            'radial_angular_coverage': round(coverage, 4),
            'radial_angular_regularity': round(gap_regularity, 4),
            'radial_linear_penalty': round(linear_penalty, 4),
            'radial_sig_bonus': round(sig_bonus, 4),
            'radial_convergence_bonus': round(convergence_bonus, 4),
            'radial_orbital_bonus': round(orbital_bonus, 4),
            'radial_fitness_score': result[0],
            'radial_center_linearity': round(pca_ratio, 4),
        })


def _network_fitness(units, centers, structural_elements=None, return_signals=False):
    """How well do units form a freeform/network layout? (Phase 19)

    A network/freeform layout is characterized by:
    - Irregular spatial distribution (high positional entropy)
    - High distance variance between elements
    - Presence of connector shapes (cxnSp) linking elements
    - Low fitness for all other layout types

    Returns (fitness_score, fine_type) or FitnessResult if return_signals=True.
    """
    N = len(centers)
    if N < 3:
        return (0.0, "network")

    # --- Entropy: discretize positions into a grid, compute Shannon entropy ---
    xs = [c[0] for c in centers]
    ys = [c[1] for c in centers]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)
    x_range = max(x_max - x_min, 1)
    y_range = max(y_max - y_min, 1)

    grid_size = max(3, int(math.sqrt(N)))
    bins: Dict[Tuple[int, int], int] = {}
    for cx, cy in centers:
        gx = min(grid_size - 1, int((cx - x_min) / x_range * grid_size))
        gy = min(grid_size - 1, int((cy - y_min) / y_range * grid_size))
        bins[(gx, gy)] = bins.get((gx, gy), 0) + 1

    # Shannon entropy normalized by max possible entropy
    max_entropy = math.log(N) if N > 1 else 1.0
    entropy = 0.0
    for count in bins.values():
        p = count / N
        if p > 0:
            entropy -= p * math.log(p)
    entropy_score = entropy / max_entropy if max_entropy > 0 else 0.0

    # --- Distance variance: coefficient of variation² of pairwise distances ---
    dists = []
    for i in range(N):
        for j in range(i + 1, N):
            d = math.sqrt((centers[i][0] - centers[j][0]) ** 2 +
                          (centers[i][1] - centers[j][1]) ** 2)
            dists.append(d)

    if dists:
        mean_d = sum(dists) / len(dists)
        if mean_d > 0:
            var_d = sum((d - mean_d) ** 2 for d in dists) / len(dists)
            cv_sq = var_d / (mean_d * mean_d)
            # High CV² = irregular spacing = network-like
            distance_irregularity = min(1.0, cv_sq * 2.0)
        else:
            distance_irregularity = 0.0
    else:
        distance_irregularity = 0.0

    # --- Connectivity: count cxnSp connector shapes ---
    connectivity_score = 0.0
    if structural_elements:
        cxn_count = 0
        for elem in structural_elements:
            tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
            if tag == 'cxnSp':
                cxn_count += 1
        if cxn_count >= 2:
            # More connectors relative to nodes = more network-like
            connectivity_score = min(1.0, cxn_count / N)

    # Combine
    fitness = (0.35 * entropy_score + 0.30 * distance_irregularity
               + 0.35 * connectivity_score)
    fitness = max(0.0, min(1.0, fitness))

    fine_type = "network"
    if connectivity_score > 0.5:
        fine_type = "network"
    elif distance_irregularity > 0.6:
        fine_type = "custom_freeform"

    result = (round(fitness, 4), fine_type)
    if not return_signals:
        return result

    cxn_count = 0
    if structural_elements:
        for elem in structural_elements:
            tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
            if tag == 'cxnSp':
                cxn_count += 1

    return FitnessResult(
        score=result[0], fine_type=result[1],
        signals={
            'net_entropy': round(entropy_score, 4),
            'net_distance_irregularity': round(distance_irregularity, 4),
            'net_connectivity': round(cxn_count / N if N > 0 else 0, 4),
            'net_fitness_score': result[0],
        })


def _detect_preset_signal(unit_elements) -> Tuple[str, float]:
    """Scan unit elements for prstGeom presets, return (fine_type, confidence)."""
    preset_counts: Dict[str, int] = {}
    total_units = 0

    for elem_list in unit_elements:
        total_units += 1
        if not isinstance(elem_list, list):
            elem_list = [elem_list]
        for elem in elem_list:
            _scan_presets(elem, preset_counts)

    if not preset_counts:
        return ("", 0.0)

    dominant_preset = max(preset_counts, key=preset_counts.get)
    count = preset_counts[dominant_preset]

    if dominant_preset in _PRESET_TYPE_MAP:
        proportion = count / total_units if total_units > 0 else 0
        if proportion > 0.5:
            return (_PRESET_TYPE_MAP[dominant_preset], 0.95)
        elif proportion > 0.25:
            return (_PRESET_TYPE_MAP[dominant_preset], 0.80)

    return ("", 0.0)


def _has_custgeom(elem) -> bool:
    """Check if element tree contains any custGeom shape."""
    tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
    if tag == 'sp':
        sp_pr = elem.find('{%s}spPr' % NS['a'])
        if sp_pr is None:
            sp_pr = elem.find('{%s}spPr' % NS['p'])
        if sp_pr is not None:
            cust_geom = sp_pr.find('{%s}custGeom' % NS['a'])
            if cust_geom is not None:
                return True
    for child in elem:
        if _has_custgeom(child):
            return True
    return False


def _bucket_positions(positions, tolerance):
    """Group positions into buckets within tolerance."""
    if not positions:
        return []
    buckets = [positions[0]]
    for p in positions[1:]:
        if p - buckets[-1] > tolerance:
            buckets.append(p)
    return buckets


def _is_monotonic_with_variation(values) -> bool:
    """Check if values show a tapering trend.

    Uses Spearman rank correlation (|rho| >= 0.7) instead of strict
    monotonicity.  This survives minor reversals from perspective
    distortion (e.g. funnel1 zigzag).

    Also rejects bimodal distributions (e.g. comparison layouts with
    alternating large/small) where the max gap between sorted values
    exceeds 60% of total range.
    """
    N = len(values)
    if N < 3:
        return False
    val_range = max(values) - min(values)
    if val_range < max(values) * 0.10:
        return False  # < 10% variation = not a taper

    # Bimodal rejection: if values cluster into 2 groups, not gradual taper
    if N >= 4:
        sorted_vals = sorted(values)
        gaps = [sorted_vals[i + 1] - sorted_vals[i] for i in range(N - 1)]
        if max(gaps) > val_range * 0.6:
            return False  # bimodal distribution

    # Spearman rank correlation with index
    # rank_map[i] = rank of values[i] in sorted order
    indexed = sorted(range(N), key=lambda i: values[i])
    rank_map = [0] * N
    for rank, idx in enumerate(indexed):
        rank_map[idx] = rank

    mean_rank = (N - 1) / 2.0
    mean_idx = (N - 1) / 2.0
    num = sum((rank_map[i] - mean_rank) * (i - mean_idx) for i in range(N))
    den_r = math.sqrt(sum((rank_map[i] - mean_rank) ** 2 for i in range(N)))
    den_i = math.sqrt(sum((i - mean_idx) ** 2 for i in range(N)))

    if den_r * den_i == 0:
        return False

    rho = num / (den_r * den_i)
    return abs(rho) >= 0.7  # |rho| >= 0.7 = strong taper trend


# ---------------------------------------------------------------------------
# Post-axis fine-type inference (legacy — called after axis is set)
# ---------------------------------------------------------------------------

# Preset shape names → fine types
_PRESET_TYPE_MAP = {
    "chevron": "chevron_process",
    "homePlate": "chevron_process",
    "notchedRightArrow": "arrow_process",
    "rightArrow": "arrow_process",
    "stripedRightArrow": "arrow_process",
    "funnel": "funnel",
    "triangle": "triangle",
    "trapezoid": "frustum",
    "pentagon": "chevron_process",
    "hexagon": "chevron_process",
    "ribbon2": "ribbon",
    "ribbon": "ribbon",
    "wave": "wave",
    "pie": "pie",
    "donut": "donut_ring",
    "gear6": "radial_hub_spoke",
    "gear9": "radial_hub_spoke",
    "star4": "radial_hub_spoke",
    "star5": "radial_hub_spoke",
    "star6": "radial_hub_spoke",
    "star8": "radial_hub_spoke",
    "flowChartProcess": "flowchart",
    "flowChartDecision": "decision_tree",
    "flowChartTerminator": "flowchart",
    "flowChartConnector": "flowchart",
}

# Coarse type → default fine type
_COARSE_TO_FINE = {
    "funnel": "funnel",
    "cycle": "cycle_circular_arrows",
    "timeline": "timeline_linear",
    "process": "horizontal_process",
    "comparison": "comparison",
}


def infer_fine_type(desc, unit_elements) -> str:
    """Infer fine-grained type from descriptor AFTER axis is set (legacy path).

    Used by Phase 10B type_specific metadata. For Shape-First detection,
    use infer_fine_type_early() which runs BEFORE axis detection.

    Priority:
    1. Preset shape names (prstGeom prst attribute)
    2. Axis + taper patterns
    3. Grid detection
    4. Radial detection
    5. Coarse type fallback
    """
    # 1. Scan for preset shape names
    preset_counts: Dict[str, int] = {}
    for elem_list in unit_elements:
        if not isinstance(elem_list, list):
            elem_list = [elem_list]
        for elem in elem_list:
            _scan_presets(elem, preset_counts)

    if preset_counts:
        # Most common preset determines type
        dominant_preset = max(preset_counts, key=preset_counts.get)
        if dominant_preset in _PRESET_TYPE_MAP:
            return _PRESET_TYPE_MAP[dominant_preset]

    # 2. Axis + taper patterns
    cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
    taper_type = cg.get("taper_type", "none")
    taper_dir = cg.get("taper_direction", "none")

    if desc.axis == "vertical" and taper_type != "none":
        if taper_dir == "descending":
            return "funnel"
        elif taper_dir == "ascending":
            return "pyramid"

    # 3. Grid detection
    if getattr(desc, 'grid_cols', 0) > 0:
        return "matrix"

    # 4. Radial detection
    if desc.axis == "radial":
        return "cycle_circular_arrows"

    # 5. Coarse type fallback — use slide_analyzer layout_type if available
    if desc.axis == "horizontal":
        if taper_type != "none":
            return "chevron_process"
        return "horizontal_process"

    if desc.axis == "vertical":
        return "list"

    return "horizontal_process"


def _scan_presets(elem, preset_counts: Dict[str, int]):
    """Recursively scan an element tree for prstGeom preset names."""
    # Check sp elements
    tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
    if tag == 'sp':
        sp_pr = elem.find('{%s}spPr' % NS['a'])
        if sp_pr is None:
            sp_pr = elem.find('{%s}spPr' % NS['p'])
        if sp_pr is not None:
            prst_geom = sp_pr.find('{%s}prstGeom' % NS['a'])
            if prst_geom is not None:
                prst = prst_geom.get('prst')
                if prst:
                    preset_counts[prst] = preset_counts.get(prst, 0) + 1

    # Recurse into children
    for child in elem:
        _scan_presets(child, preset_counts)


# ---------------------------------------------------------------------------
# Cat 37: Baseline detector (runs for ALL templates)
# ---------------------------------------------------------------------------

def _detect_baseline(fine_type: str, desc, units, unit_elements,
                     parent_grp) -> Dict:
    """Baseline geometry applicable to all infographic types (Cat 37)."""
    cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
    centering = cg.get("centering_rule", "none")

    # Per-stage bounding boxes and centers
    object_bboxes = []
    object_centers = []
    geometry_sources = []
    preset_types = []

    for i, u in enumerate(units):
        object_bboxes.append({"x": u.x, "y": u.y, "cx": u.cx, "cy": u.cy})
        object_centers.append({
            "x": u.x + u.cx // 2,
            "y": u.y + u.cy // 2,
        })

        # Determine geometry source and preset type per stage
        src, prst = _stage_geometry_info(unit_elements, i)
        geometry_sources.append(src)
        preset_types.append(prst)

    # Symmetry from centering rule
    sym_v = centering in ("center_x", "center_both")
    sym_h = centering in ("center_y", "center_both")

    # Ratio to slide
    ratio_to_slide = []
    for u in units:
        ratio_to_slide.append({
            "width": round(u.cx / SLIDE_CX, 6) if SLIDE_CX > 0 else 0,
            "height": round(u.cy / SLIDE_CY, 6) if SLIDE_CY > 0 else 0,
        })

    return {
        "category": 37,
        "infographic_type": _fine_to_coarse(fine_type),
        "infographic_subtype": fine_type,
        "object_bbox": object_bboxes,
        "object_center": object_centers,
        "geometry_source": geometry_sources,
        "preset_shape_type": preset_types,
        "symmetry_vertical": sym_v,
        "symmetry_horizontal": sym_h,
        "ratio_to_slide": ratio_to_slide,
    }


def _stage_geometry_info(unit_elements, stage_idx):
    """Return (geometry_source, preset_name) for a stage.

    geometry_source: "preset" if prstGeom found, "custom" if custGeom, else "group"
    preset_name: the prst attribute value, or None
    """
    if stage_idx >= len(unit_elements):
        return "group", None

    elem = unit_elements[stage_idx]
    elems = elem if isinstance(elem, list) else [elem]

    for el in elems:
        src, prst = _find_geometry_in_tree(el)
        if src != "group":
            return src, prst

    return "group", None


def _find_geometry_in_tree(elem):
    """Search element tree for first prstGeom or custGeom."""
    tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
    if tag == 'sp':
        sp_pr = elem.find('{%s}spPr' % NS['a'])
        if sp_pr is None:
            sp_pr = elem.find('{%s}spPr' % NS['p'])
        if sp_pr is not None:
            prst_geom = sp_pr.find('{%s}prstGeom' % NS['a'])
            if prst_geom is not None:
                return "preset", prst_geom.get('prst')
            cust_geom = sp_pr.find('{%s}custGeom' % NS['a'])
            if cust_geom is not None:
                return "custom", None

    for child in elem:
        src, prst = _find_geometry_in_tree(child)
        if src != "group":
            return src, prst

    return "group", None


def _fine_to_coarse(fine_type: str) -> str:
    """Map fine type to coarse type category."""
    _MAP = {
        "funnel": "funnel", "frustum": "funnel", "pyramid": "funnel",
        "triangle": "funnel", "hourglass": "funnel",
        "cycle_circular_arrows": "cycle", "donut_ring": "cycle",
        "radial_hub_spoke": "cycle", "wheel_orbit": "cycle",
        "pie": "cycle", "petal": "cycle", "target": "cycle",
        "chevron_process": "process", "arrow_process": "process",
        "horizontal_process": "process", "ribbon": "process",
        "staircase": "process",
        "timeline_linear": "timeline", "timeline_curved": "timeline",
        "roadmap": "timeline",
        "comparison": "comparison", "venn": "comparison",
        "matrix": "comparison", "quadrant": "comparison",
        "list": "process",
    }
    return _MAP.get(fine_type, "process")


# ---------------------------------------------------------------------------
# Cat 47: Funnel detector
# ---------------------------------------------------------------------------

@register_detector("funnel")
def _detect_funnel(desc, units, unit_elements, parent_grp) -> Dict:
    """Extract funnel-specific geometry (Cat 47)."""
    cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
    N = len(units)
    if N < 2:
        return {"category": 47}

    is_vertical = (desc.axis == "vertical")

    # Stage dimensions along cross-axis and progress-axis
    if is_vertical:
        stage_widths = [u.cx for u in units]
        stage_heights = [u.cy for u in units]
        stage_tops = [u.y for u in units]
    else:
        stage_widths = [u.cy for u in units]
        stage_heights = [u.cx for u in units]
        stage_tops = [u.x for u in units]

    top_width = stage_widths[0]
    bottom_width = stage_widths[-1]
    overall_height = sum(stage_heights)

    # Boundary Y positions (top of each stage)
    boundary_positions = stage_tops[:]

    # Center spine
    vc = cg.get("visual_center", {})
    center_spine = vc.get("x", 0) if is_vertical else vc.get("y", 0)

    # Wall angles: angle = atan((top_width - bottom_width) / 2 / overall_height)
    if overall_height > 0:
        half_taper = abs(top_width - bottom_width) / 2
        wall_angle_rad = math.atan2(half_taper, overall_height)
        wall_angle_deg = round(math.degrees(wall_angle_rad), 2)
    else:
        wall_angle_deg = 0.0

    # Per-stage top/bottom widths (interpolated from actual positions)
    per_stage_top_width = []
    per_stage_bottom_width = []
    for i in range(N):
        w = stage_widths[i]
        if i == 0:
            per_stage_top_width.append(w)
        else:
            # Top of this stage = bottom of previous stage
            per_stage_top_width.append(stage_widths[i - 1] if i > 0 else w)
        per_stage_bottom_width.append(w)

    # Check symmetry: left and right wall angles within 2 degrees
    # For symmetric funnels, left wall angle == right wall angle
    if is_vertical and N >= 2:
        left_edges_top = [u.x for u in units]
        right_edges_top = [u.x + u.cx for u in units]
        left_taper = abs(left_edges_top[0] - left_edges_top[-1])
        right_taper = abs(right_edges_top[0] - right_edges_top[-1])
        if overall_height > 0:
            left_angle = math.degrees(math.atan2(left_taper, overall_height))
            right_angle = math.degrees(math.atan2(right_taper, overall_height))
            is_symmetric = abs(left_angle - right_angle) < 2.0
        else:
            left_angle = right_angle = 0.0
            is_symmetric = True
    else:
        left_angle = right_angle = wall_angle_deg
        is_symmetric = True

    # Taper direction
    taper_dir = cg.get("taper_direction", "none")
    is_inverted = (taper_dir == "ascending")

    # Reuse visual taper ratios from opaque_transforms if available
    ot = cg.get("opaque_transforms", {})
    visual_taper_ratios = ot.get("visual_taper_ratios")

    return {
        "category": 47,
        "funnel_overall_height": overall_height,
        "funnel_top_width": top_width,
        "funnel_bottom_width": bottom_width,
        "funnel_center_spine_x": center_spine,
        "funnel_left_wall_angle": round(left_angle, 2),
        "funnel_right_wall_angle": round(right_angle, 2),
        "funnel_per_stage_top_width": per_stage_top_width,
        "funnel_per_stage_bottom_width": per_stage_bottom_width,
        "funnel_per_stage_height": stage_heights,
        "funnel_boundary_y_positions": boundary_positions,
        "funnel_symmetry": is_symmetric,
        "funnel_visual_taper_ratios": visual_taper_ratios,
        "funnel_is_inverted": is_inverted,
        "funnel_wall_curvature": "straight",
    }


# Also register for pyramid (inverted funnel)
@register_detector("pyramid")
def _detect_pyramid(desc, units, unit_elements, parent_grp) -> Dict:
    """Pyramid is an inverted funnel (Cat 49)."""
    result = _detect_funnel(desc, units, unit_elements, parent_grp)
    result["category"] = 49
    return result


@register_detector("frustum")
def _detect_frustum(desc, units, unit_elements, parent_grp) -> Dict:
    """Frustum is a truncated funnel (Cat 48)."""
    result = _detect_funnel(desc, units, unit_elements, parent_grp)
    result["category"] = 48
    return result



# ---------------------------------------------------------------------------
# Cat 40: Chevron/process detector
# ---------------------------------------------------------------------------

@register_detector("chevron_process")
def _detect_chevron(desc, units, unit_elements, parent_grp) -> Dict:
    """Extract chevron-specific geometry (Cat 40)."""
    cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
    N = len(units)
    if N < 2:
        return {"category": 40, "chevron_count": N}

    is_horizontal = (desc.axis == "horizontal")

    # Stage widths along progress axis
    if is_horizontal:
        stage_widths = [u.cx for u in units]
        stage_positions = [u.x for u in units]
    else:
        stage_widths = [u.cy for u in units]
        stage_positions = [u.y for u in units]

    # Extract adj values from prstGeom in unit elements
    head_angles = []
    tail_angles = []
    notch_depths = []

    for i, elem_group in enumerate(unit_elements):
        elems = elem_group if isinstance(elem_group, list) else [elem_group]
        adj_vals = _extract_adj_values(elems)
        if adj_vals:
            # For chevrons, adj1 typically controls the notch depth
            # Convert from 1/50000 scale to degrees
            adj1 = adj_vals.get("adj", None)
            if adj1 is not None:
                # adj value is in 1/50000 units of shape width
                notch_frac = adj1 / 100000.0
                notch_emu = int(notch_frac * stage_widths[i]) if i < len(stage_widths) else 0
                notch_depths.append(notch_emu)
                # Approximate head angle from notch depth and height
                if is_horizontal:
                    half_h = units[i].cy / 2 if i < N else 1
                else:
                    half_h = units[i].cx / 2 if i < N else 1
                if half_h > 0 and notch_emu > 0:
                    angle = math.degrees(math.atan2(half_h, notch_emu))
                    head_angles.append(round(angle, 2))

    # Compute overlap from desc
    overlap_ratio = cg.get("overlap_ratio", desc.overlap_ratio)
    avg_width = sum(stage_widths) / N if N > 0 else 0
    chevron_overlap = round(overlap_ratio * avg_width, 0) if avg_width > 0 else 0

    # Shaft length = width minus notch depth
    avg_notch = sum(notch_depths) / len(notch_depths) if notch_depths else 0
    shaft_lengths = [w - avg_notch for w in stage_widths]

    # Seam positions: where chevrons connect
    seam_positions = []
    for i in range(N - 1):
        seam = stage_positions[i] + stage_widths[i]
        seam_positions.append(seam)

    # Taper consistency: all progress-axis widths approximately equal
    # (use actual stage_widths, not canonical width_ratios which are cross-axis)
    if stage_widths:
        max_w = max(stage_widths)
        w_ratios = [w / max_w for w in stage_widths] if max_w > 0 else [1.0] * N
        taper_consistent = all(abs(r - 1.0) < 0.05 for r in w_ratios)
    else:
        taper_consistent = True

    # Edge symmetry (top/bottom edges)
    edge_symmetric = True
    if is_horizontal and N >= 2:
        y_positions = [u.y for u in units]
        heights = [u.cy for u in units]
        centers = [y + h // 2 for y, h in zip(y_positions, heights)]
        if centers:
            center_range = max(centers) - min(centers)
            avg_h = sum(heights) / len(heights) if heights else 1
            edge_symmetric = center_range / avg_h < 0.05 if avg_h > 0 else True

    return {
        "category": 40,
        "chevron_count": N,
        "chevron_head_angle": head_angles[0] if head_angles else None,
        "chevron_tail_angle": head_angles[-1] if head_angles else None,
        "chevron_notch_depth": int(avg_notch),
        "chevron_overlap": int(chevron_overlap),
        "chevron_shaft_length": shaft_lengths,
        "chevron_edge_symmetry": edge_symmetric,
        "chevron_seam_positions": seam_positions,
        "chevron_taper_consistency": taper_consistent,
    }


def _extract_adj_values(elements) -> Dict[str, float]:
    """Extract adjustment values from prstGeom in element tree."""
    for elem in elements:
        result = _find_adj_in_tree(elem)
        if result:
            return result
    return {}


def _find_adj_in_tree(elem) -> Optional[Dict[str, float]]:
    """Recursively find prstGeom adj values."""
    tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
    if tag == 'sp':
        sp_pr = elem.find('{%s}spPr' % NS['a'])
        if sp_pr is None:
            sp_pr = elem.find('{%s}spPr' % NS['p'])
        if sp_pr is not None:
            prst_geom = sp_pr.find('{%s}prstGeom' % NS['a'])
            if prst_geom is not None:
                av_lst = prst_geom.find('{%s}avLst' % NS['a'])
                if av_lst is not None:
                    result = {}
                    for gd in av_lst.findall('{%s}gd' % NS['a']):
                        name = gd.get('name', '')
                        try:
                            val = float(gd.get('fmla', '').replace('val ', ''))
                        except (ValueError, AttributeError):
                            continue
                        result[name] = val
                    if result:
                        return result

    for child in elem:
        result = _find_adj_in_tree(child)
        if result:
            return result
    return None


# ---------------------------------------------------------------------------
# Cat 52-56: Cycle / Radial detectors
# ---------------------------------------------------------------------------

@register_detector("cycle_circular_arrows")
def _detect_cycle(desc, units, unit_elements, parent_grp) -> Dict:
    """Extract cycle/circular geometry (Cat 52)."""
    cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
    N = len(units)
    if N < 2:
        return {"category": 52, "cycle_segment_count": N}

    # Visual center as hub
    vc = cg.get("visual_center", {})
    hub_x = vc.get("x", SLIDE_CX // 2)
    hub_y = vc.get("y", SLIDE_CY // 2)

    # Compute distances and angles from hub to each stage center
    centers = [(u.x + u.cx // 2, u.y + u.cy // 2) for u in units]
    distances = []
    angles = []

    for cx, cy in centers:
        dx = cx - hub_x
        dy = cy - hub_y
        dist = math.sqrt(dx * dx + dy * dy)
        distances.append(dist)
        angle = math.degrees(math.atan2(dy, dx)) % 360
        angles.append(round(angle, 2))

    outer_radius = max(distances) if distances else 0
    inner_radius = min(distances) if distances else 0

    # Per-segment sweep angle
    sorted_angles = sorted(angles)
    sweeps = []
    for i in range(len(sorted_angles)):
        next_i = (i + 1) % len(sorted_angles)
        gap = (sorted_angles[next_i] - sorted_angles[i]) % 360
        sweeps.append(round(gap, 2))

    # Gap angle: angular space NOT covered by stage segments.
    # Sweeps from sorted angles always sum to 360 (full partition),
    # so actual gap = 0 for full-circle templates.
    total_sweep = sum(sweeps) if sweeps else 0
    actual_gap = max(0, 360 - total_sweep)
    gap_angle = round(actual_gap / N, 2) if N > 0 else 0

    # Flow direction: check if angles increase clockwise
    if len(angles) >= 2:
        # Check if the angular order matches spatial order
        diffs = [(angles[(i + 1) % N] - angles[i]) % 360 for i in range(N)]
        cw_count = sum(1 for d in diffs if d < 180)
        flow_direction = "clockwise" if cw_count > N // 2 else "counterclockwise"
    else:
        flow_direction = "clockwise"

    # Hub size: check if there's a central element (distance < outer_radius * 0.3)
    hub_size = 0

    # Solution2: Detect orientation mode from source unit bboxes
    # Compare each unit's major axis to the radial vector from center.
    # If major axis aligns with radial → radial_outward
    # If major axis aligns with tangent → tangential
    # If units are roughly square → upright (no rotation needed)
    radial_score = 0
    tangential_score = 0
    for i, u in enumerate(units):
        if i >= len(angles):
            break
        angle_rad = math.radians(angles[i])
        radial_vec = (math.cos(angle_rad), math.sin(angle_rad))
        # Major axis: longer dimension direction
        if u.cx > u.cy * 1.3:
            # Landscape: major axis is horizontal in slide space
            major_vec = (1.0, 0.0)
        elif u.cy > u.cx * 1.3:
            # Portrait: major axis is vertical in slide space
            major_vec = (0.0, 1.0)
        else:
            # Square: neither direction, skip
            continue
        # Dot product with radial direction
        dot_radial = abs(major_vec[0] * radial_vec[0] + major_vec[1] * radial_vec[1])
        tangent_vec = (-math.sin(angle_rad), math.cos(angle_rad))
        dot_tangent = abs(major_vec[0] * tangent_vec[0] + major_vec[1] * tangent_vec[1])
        if dot_radial > dot_tangent:
            radial_score += 1
        else:
            tangential_score += 1

    if radial_score > tangential_score:
        orientation_mode = "radial_outward"
    elif tangential_score > radial_score:
        orientation_mode = "tangential"
    else:
        orientation_mode = "upright"

    # Text mode: radial templates with rotation typically need upright text
    text_mode = "always_upright" if orientation_mode != "upright" else "follow_body"

    return {
        "category": 52,
        "cycle_outer_radius": round(outer_radius, 0),
        "cycle_inner_radius": round(inner_radius, 0),
        "cycle_segment_count": N,
        "cycle_per_segment_sweep": sweeps,
        "cycle_gap_angle": round(gap_angle, 2),
        "cycle_flow_direction": flow_direction,
        "cycle_hub_size": hub_size,
        "cycle_stage_angles": angles,
        "orientation_mode": orientation_mode,
        "text_mode": text_mode,
    }


# ---------------------------------------------------------------------------
# Universal Geometry Extractor — computes governance-relevant fields for ANY type
# ---------------------------------------------------------------------------

# Map each type to its geometric family for extraction strategy
_TYPE_FAMILY_MAP = {
    # Linear/stacked: uniform or tapered stages along one axis
    "list": "linear", "horizontal_process": "linear", "arrow_process": "linear",
    "ribbon": "linear", "timeline_linear": "linear", "roadmap": "linear",
    "staircase": "linear", "bridge": "linear", "layer_cake": "linear",
    "stacked_blocks": "linear", "battery": "linear", "thermometer": "linear",
    "kpi_cards": "linear", "photo": "linear", "comparison": "linear",
    # Taper (linear + cross-axis size change)
    "funnel": "taper", "pyramid": "taper", "frustum": "taper",
    "triangle": "taper", "hourglass": "taper", "pyramid_list": "taper",
    # Radial: stages around a center
    "cycle_circular_arrows": "radial",
    "donut_ring": "radial", "pie": "radial", "radial_hub_spoke": "radial",
    "wheel_orbit": "radial", "target": "radial", "petal": "radial",
    "venn": "radial",
    # Grid: rows × columns arrangement
    "matrix": "grid", "quadrant": "grid", "grid_heatmap": "grid",
    "calendar": "grid", "table_infographic": "grid",
    # Curve/path: stages along a non-linear path
    "timeline_curved": "curve", "wave": "curve", "spiral": "curve",
    "infinity": "curve", "mountain": "curve",
    # Tree/flow: branching node structures
    "hierarchy": "tree", "org_chart": "tree", "decision_tree": "tree",
    "flowchart": "tree", "tree": "tree",
    "swimlane": "tree", "sankey": "tree", "fishbone": "tree",
    # Network/freeform: irregular spatial distribution
    "network": "network", "custom_freeform": "network",
    # Misc: unique layouts
    "gauge": "misc", "device_mockup": "misc", "map": "misc",
    "nested": "misc", "callout": "misc", "smartart": "misc",
    "grouped_composite": "misc", "connector_driven": "misc",
    "custom_freeform": "misc",
}


def _extract_universal_geometry(desc, units, unit_elements, parent_grp,
                                 fine_type: str) -> Dict:
    """Extract governance-relevant geometry for ANY type.

    Computes fields that the generation pipeline actually reads:
    - Taper fields (funnel_*): wall angles, top/bottom widths
    - Radial fields (cycle_*): outer_radius, center, angles, sweeps
    - Spacing fields: chevron_overlap (uniform sizing signal)
    - Adj values from prstGeom
    - Size progression ratios

    The generation pipeline dispatches on FIELD PRESENCE, not type name:
      cycle_outer_radius present → radial path
      funnel_left_wall_angle present → taper path
      chevron_overlap present → uniform cross path
      neither → ratio interpolation fallback
    """
    family = _TYPE_FAMILY_MAP.get(fine_type, "linear")
    cg = desc.canonical_geometry if hasattr(desc, 'canonical_geometry') else {}
    N = len(units)
    result = {}

    if N < 2:
        return result

    # ── Common: adj parameter extraction for ALL types ──
    all_adj_values = []
    for i, elem_group in enumerate(unit_elements):
        elems = elem_group if isinstance(elem_group, list) else [elem_group]
        adj_vals = _extract_adj_values(elems)
        all_adj_values.append(adj_vals)
    if any(all_adj_values):
        result["adj_parameters"] = all_adj_values

    # ── RADIAL FAMILY: extract cycle_* fields ──
    if family == "radial":
        result.update(_extract_radial_fields(desc, units, cg))
        result.update(_extract_arc_ring_geometry(
            desc, units, unit_elements, cg))
        return result

    # ── TAPER FAMILY: extract funnel_* fields ──
    if family == "taper":
        result.update(_extract_taper_fields(desc, units, cg))
        return result

    # ── GRID FAMILY: extract grid layout fields ──
    if family == "grid":
        result.update(_extract_grid_fields(desc, units, cg))
        return result

    # ── CURVE FAMILY: extract path/curve fields ──
    if family == "curve":
        result.update(_extract_curve_fields(desc, units, cg))
        return result

    # ── TREE FAMILY: extract node/level fields ──
    if family == "tree":
        result.update(_extract_tree_fields(desc, units, cg))
        return result

    # ── LINEAR FAMILY (default): extract spacing/sizing fields ──
    result.update(_extract_linear_fields(desc, units, cg))
    return result


def _extract_radial_fields(desc, units, cg) -> Dict:
    """Extract cycle_* governance fields from actual stage positions."""
    N = len(units)
    vc = cg.get("visual_center", {})
    hub_x = vc.get("x", 0)
    hub_y = vc.get("y", 0)
    # Fix 5: If visual_center missing, compute circle-fit from unit positions
    if hub_x == 0 and hub_y == 0 and N >= 2:
        import warnings
        warnings.warn("_extract_radial_fields: visual_center missing, using unit centroid")
        centers = [(u.x + u.cx // 2, u.y + u.cy // 2) for u in units]
        hub_x = sum(c[0] for c in centers) // N
        hub_y = sum(c[1] for c in centers) // N

    centers = [(u.x + u.cx // 2, u.y + u.cy // 2) for u in units]
    distances = []
    angles = []

    for cx, cy in centers:
        dx = cx - hub_x
        dy = cy - hub_y
        dist = math.sqrt(dx * dx + dy * dy)
        distances.append(dist)
        angle = math.degrees(math.atan2(dy, dx)) % 360
        angles.append(round(angle, 2))

    outer_radius = max(distances) if distances else 0
    inner_radius = min(distances) if distances else 0

    sorted_angles = sorted(angles)
    sweeps = []
    for i in range(len(sorted_angles)):
        next_i = (i + 1) % len(sorted_angles)
        gap = (sorted_angles[next_i] - sorted_angles[i]) % 360
        sweeps.append(round(gap, 2))
    total_sweep = sum(sweeps) if sweeps else 0
    actual_gap = max(0, 360 - total_sweep)
    gap_angle = round(actual_gap / N, 2) if N > 0 else 0

    if len(angles) >= 2:
        diffs = [(angles[(i + 1) % N] - angles[i]) % 360 for i in range(N)]
        cw_count = sum(1 for d in diffs if d < 180)
        flow_direction = "clockwise" if cw_count > N // 2 else "counterclockwise"
    else:
        flow_direction = "clockwise"

    # Solution2: Orientation detection (same as _detect_cycle)
    radial_score = 0
    tangential_score = 0
    for i, u in enumerate(units):
        if i >= len(angles):
            break
        angle_rad = math.radians(angles[i])
        radial_vec = (math.cos(angle_rad), math.sin(angle_rad))
        if u.cx > u.cy * 1.3:
            major_vec = (1.0, 0.0)
        elif u.cy > u.cx * 1.3:
            major_vec = (0.0, 1.0)
        else:
            continue
        dot_radial = abs(major_vec[0] * radial_vec[0] + major_vec[1] * radial_vec[1])
        tangent_vec = (-math.sin(angle_rad), math.cos(angle_rad))
        dot_tangent = abs(major_vec[0] * tangent_vec[0] + major_vec[1] * tangent_vec[1])
        if dot_radial > dot_tangent:
            radial_score += 1
        else:
            tangential_score += 1

    if radial_score > tangential_score:
        orientation_mode = "radial_outward"
    elif tangential_score > radial_score:
        orientation_mode = "tangential"
    else:
        orientation_mode = "upright"
    text_mode = "always_upright" if orientation_mode != "upright" else "follow_body"

    return {
        "cycle_outer_radius": round(outer_radius, 0),
        "cycle_inner_radius": round(inner_radius, 0),
        "cycle_segment_count": N,
        "cycle_per_segment_sweep": sweeps,
        "cycle_gap_angle": round(gap_angle, 2),
        "cycle_flow_direction": flow_direction,
        "cycle_hub_size": 0,
        "cycle_stage_angles": angles,
        "orientation_mode": orientation_mode,
        "text_mode": text_mode,
    }


def _extract_arc_ring_geometry(desc, units, unit_elements, cg) -> Dict:
    """Extract arc ring radii using structural path analysis.

    Core radial system (per ChatGPT / standard geometry):
      Center (Cx, Cy)      = visual_center
      Inner radius R1      = arc body inner ring (cubic endpoints only)
      Outer radius R2      = arc body outer ring (cubic endpoints only)
      Placement radius R   = (R1 + R2) / 2  (mid-ring)
      Start angle theta0   = angular position of first stage
      Arrow tip            = peak_radius - R2

    Separates cubic Bezier endpoints (true arc rings) from
    moveTo/lnTo vertices (arrow tips, transitions) using gap-based
    clustering on cubic radii.  This prevents arrow/transition
    vertices from corrupting the ring radius averages.
    """
    A = NS['a']
    P = NS['p']
    N = len(units)
    if N < 2:
        return {}

    vc = cg.get("visual_center", {})
    hub_x = vc.get("x", 0)
    hub_y = vc.get("y", 0)
    # Fix 5: Validate center exists
    if hub_x == 0 and hub_y == 0 and N >= 2:
        centers = [(u.x + u.cx // 2, u.y + u.cy // 2) for u in units]
        hub_x = sum(c[0] for c in centers) // N
        hub_y = sum(c[1] for c in centers) // N

    all_outer_cubic = []   # cubic endpoints on outer ring
    all_inner_cubic = []   # cubic endpoints on inner ring
    all_path_ratios = []
    all_peak_radii = []    # max non-cubic radius per stage (arrow peak)
    all_stage_angles = []  # angular position of each stage's arc midpoint

    for i, elem_group in enumerate(unit_elements):
        elems = elem_group if isinstance(elem_group, list) else [elem_group]
        for elem in elems:
            cust_shapes = []
            if elem.tag == '{%s}sp' % P:
                cg_el = elem.find('.//{%s}custGeom' % A)
                if cg_el is not None:
                    cust_shapes.append((elem, cg_el))
            else:
                for child in elem:
                    if child.tag == '{%s}sp' % P:
                        cg_el = child.find('.//{%s}custGeom' % A)
                        if cg_el is not None:
                            cust_shapes.append((child, cg_el))

            for sp_el, cust_el in cust_shapes:
                sp_pr = sp_el.find('{%s}spPr' % P)
                if sp_pr is None:
                    sp_pr = sp_el.find('{%s}spPr' % A)
                if sp_pr is None:
                    continue
                xfrm = sp_pr.find('{%s}xfrm' % A)
                if xfrm is None:
                    continue
                off = xfrm.find('{%s}off' % A)
                ext = xfrm.find('{%s}ext' % A)
                if off is None or ext is None:
                    continue

                ox = int(off.get('x', 0))
                oy = int(off.get('y', 0))
                ecx = int(ext.get('cx', 1))
                ecy = int(ext.get('cy', 1))

                path_el = cust_el.find('{%s}pathLst/{%s}path' % (A, A))
                if path_el is None:
                    continue
                pw = int(path_el.get('w', 0))
                ph = int(path_el.get('h', 0))
                if pw <= 0 or ph <= 0:
                    continue

                ratio_w = pw / ecx
                ratio_h = ph / ecy
                all_path_ratios.append((ratio_w + ratio_h) / 2)

                sx = ecx / pw
                sy = ecy / ph

                def _vertex_r_a(pt_el):
                    """Return (radius, angle_deg) from visual center."""
                    px = int(pt_el.get('x', 0))
                    py = int(pt_el.get('y', 0))
                    slide_x = ox + px * sx
                    slide_y = oy + py * sy
                    r = math.sqrt((slide_x - hub_x) ** 2 +
                                  (slide_y - hub_y) ** 2)
                    a = math.degrees(math.atan2(slide_y - hub_y,
                                                slide_x - hub_x))
                    return r, a

                # Separate cubic endpoints from non-cubic vertices
                cubic_radii = []
                cubic_angles = []
                non_cubic_radii = []

                for cmd in path_el:
                    ctag = cmd.tag.split('}')[-1]
                    if ctag in ('moveTo', 'lnTo'):
                        pt = cmd.find('{%s}pt' % A)
                        if pt is not None:
                            r, a = _vertex_r_a(pt)
                            non_cubic_radii.append(r)
                    elif ctag == 'cubicBezTo':
                        pts = cmd.findall('{%s}pt' % A)
                        if len(pts) >= 3:
                            r, a = _vertex_r_a(pts[2])
                            cubic_radii.append(r)
                            cubic_angles.append(a)

                if len(cubic_radii) < 2:
                    continue

                # Gap-based clustering: find largest gap in sorted
                # cubic radii to split inner vs outer ring
                sorted_c = sorted(cubic_radii)
                best_gap = 0
                best_split = len(sorted_c) // 2
                for j in range(1, len(sorted_c)):
                    gap = sorted_c[j] - sorted_c[j - 1]
                    if gap > best_gap:
                        best_gap = gap
                        best_split = j

                c_inner = sorted_c[:best_split]
                c_outer = sorted_c[best_split:]

                if c_inner:
                    all_inner_cubic.append(
                        sum(c_inner) / len(c_inner))
                if c_outer:
                    all_outer_cubic.append(
                        sum(c_outer) / len(c_outer))

                # Arrow peak = max non-cubic radius
                if non_cubic_radii:
                    all_peak_radii.append(max(non_cubic_radii))

                # Stage midpoint angle (average of all cubic angles)
                if cubic_angles:
                    all_stage_angles.append(
                        sum(cubic_angles) / len(cubic_angles))

    if not all_inner_cubic or not all_outer_cubic:
        return {}

    arc_inner_r = round(sum(all_inner_cubic) / len(all_inner_cubic))
    arc_outer_r = round(sum(all_outer_cubic) / len(all_outer_cubic))
    arc_mid_r = round((arc_inner_r + arc_outer_r) / 2)
    arc_path_ratio = round(
        sum(all_path_ratios) / len(all_path_ratios), 4
    ) if all_path_ratios else 0.9198

    # Arrow tip size = peak_radius - outer_ring_radius
    if all_peak_radii:
        avg_peak = sum(all_peak_radii) / len(all_peak_radii)
        arc_tip = round(max(0, avg_peak - arc_outer_r))
    else:
        arc_tip = round((arc_outer_r - arc_inner_r) * 0.15)

    # Start angle (theta0): smallest stage angle
    arc_start_angle = round(
        min(all_stage_angles), 2
    ) if all_stage_angles else 0.0

    return {
        "arc_inner_radius": arc_inner_r,
        "arc_outer_radius": arc_outer_r,
        "arc_mid_radius": arc_mid_r,
        "arc_arrow_tip_size": arc_tip,
        "arc_path_ratio": arc_path_ratio,
        "arc_start_angle": arc_start_angle,
    }


def _extract_taper_fields(desc, units, cg) -> Dict:
    """Extract funnel_* governance fields from actual stage positions."""
    N = len(units)
    is_vertical = (desc.axis == "vertical")

    if is_vertical:
        stage_widths = [u.cx for u in units]
        stage_heights = [u.cy for u in units]
        stage_tops = [u.y for u in units]
    else:
        stage_widths = [u.cy for u in units]
        stage_heights = [u.cx for u in units]
        stage_tops = [u.x for u in units]

    top_width = stage_widths[0]
    bottom_width = stage_widths[-1]
    overall_height = sum(stage_heights)

    vc = cg.get("visual_center", {})
    center_spine = vc.get("x", 0) if is_vertical else vc.get("y", 0)

    if overall_height > 0:
        half_taper = abs(top_width - bottom_width) / 2
        wall_angle_deg = round(math.degrees(math.atan2(half_taper, overall_height)), 2)
    else:
        wall_angle_deg = 0.0

    # Per-stage widths
    per_stage_top_width = []
    per_stage_bottom_width = []
    for i in range(N):
        w = stage_widths[i]
        per_stage_top_width.append(stage_widths[i - 1] if i > 0 else w)
        per_stage_bottom_width.append(w)

    # Symmetry check
    is_symmetric = True
    left_angle = right_angle = wall_angle_deg
    if is_vertical and N >= 2:
        left_edges = [u.x for u in units]
        right_edges = [u.x + u.cx for u in units]
        left_taper = abs(left_edges[0] - left_edges[-1])
        right_taper = abs(right_edges[0] - right_edges[-1])
        if overall_height > 0:
            left_angle = round(math.degrees(math.atan2(left_taper, overall_height)), 2)
            right_angle = round(math.degrees(math.atan2(right_taper, overall_height)), 2)
            is_symmetric = abs(left_angle - right_angle) < 2.0

    taper_dir = cg.get("taper_direction", "none")
    is_inverted = (taper_dir == "ascending")
    ot = cg.get("opaque_transforms", {})
    visual_taper_ratios = ot.get("visual_taper_ratios")

    return {
        "funnel_overall_height": overall_height,
        "funnel_top_width": top_width,
        "funnel_bottom_width": bottom_width,
        "funnel_center_spine_x": center_spine,
        "funnel_left_wall_angle": left_angle,
        "funnel_right_wall_angle": right_angle,
        "funnel_per_stage_top_width": per_stage_top_width,
        "funnel_per_stage_bottom_width": per_stage_bottom_width,
        "funnel_per_stage_height": stage_heights,
        "funnel_boundary_y_positions": stage_tops,
        "funnel_symmetry": is_symmetric,
        "funnel_visual_taper_ratios": visual_taper_ratios,
        "funnel_is_inverted": is_inverted,
        "funnel_wall_curvature": "straight",
    }


def _extract_grid_fields(desc, units, cg) -> Dict:
    """Extract grid governance fields from actual stage positions."""
    N = len(units)

    # Bucket X and Y positions to find rows/cols
    xs = sorted(set(u.x for u in units))
    ys = sorted(set(u.y for u in units))
    x_buckets = _bucket_positions(xs, 300000)
    y_buckets = _bucket_positions(ys, 300000)
    n_cols = max(len(x_buckets), 1)
    n_rows = max(len(y_buckets), 1)

    # Cell sizes
    cell_widths = [u.cx for u in units]
    cell_heights = [u.cy for u in units]
    avg_cell_w = sum(cell_widths) / N if N > 0 else 0
    avg_cell_h = sum(cell_heights) / N if N > 0 else 0

    # Gaps between cells
    h_gaps = []
    if len(x_buckets) >= 2:
        for i in range(len(x_buckets) - 1):
            h_gaps.append(x_buckets[i + 1] - x_buckets[i] - round(avg_cell_w))
    v_gaps = []
    if len(y_buckets) >= 2:
        for i in range(len(y_buckets) - 1):
            v_gaps.append(y_buckets[i + 1] - y_buckets[i] - round(avg_cell_h))

    return {
        "grid_rows": n_rows,
        "grid_cols": n_cols,
        "grid_cell_width": round(avg_cell_w),
        "grid_cell_height": round(avg_cell_h),
        "grid_h_gaps": h_gaps,
        "grid_v_gaps": v_gaps,
        "grid_uniform_cells": (max(cell_widths) - min(cell_widths)) / max(max(cell_widths), 1) < 0.1,
    }


def _extract_curve_fields(desc, units, cg) -> Dict:
    """Extract path/curve governance fields from stage positions."""
    N = len(units)
    centers = [(u.x + u.cx // 2, u.y + u.cy // 2) for u in units]

    # Compute inter-stage distances along the path
    path_lengths = []
    for i in range(N - 1):
        dx = centers[i + 1][0] - centers[i][0]
        dy = centers[i + 1][1] - centers[i][1]
        path_lengths.append(round(math.sqrt(dx * dx + dy * dy)))

    total_path = sum(path_lengths) if path_lengths else 0

    # Compute curvature: deviation from straight line
    if N >= 3 and total_path > 0:
        start_to_end = math.sqrt(
            (centers[-1][0] - centers[0][0]) ** 2 +
            (centers[-1][1] - centers[0][1]) ** 2
        )
        curvature_ratio = round(total_path / max(start_to_end, 1), 3)
    else:
        curvature_ratio = 1.0

    # Detect alternating Y pattern (wave, zigzag)
    if N >= 3:
        y_deltas = [centers[i + 1][1] - centers[i][1] for i in range(N - 1)]
        alternating = sum(1 for i in range(len(y_deltas) - 1)
                         if y_deltas[i] * y_deltas[i + 1] < 0)
        is_alternating = alternating > len(y_deltas) * 0.5
    else:
        is_alternating = False

    return {
        "curve_path_lengths": path_lengths,
        "curve_total_path": total_path,
        "curve_curvature_ratio": curvature_ratio,
        "curve_is_alternating": is_alternating,
        "curve_stage_centers": [{"x": c[0], "y": c[1]} for c in centers],
    }


def _extract_tree_fields(desc, units, cg) -> Dict:
    """Extract tree/hierarchy governance fields from stage positions."""
    N = len(units)

    # Detect levels by Y-position clustering
    ys = sorted(set(u.y for u in units))
    y_levels = _bucket_positions(ys, 300000)
    n_levels = len(y_levels)

    # Stages per level
    stages_per_level = []
    for level_y in y_levels:
        count = sum(1 for u in units if abs(u.y - level_y) < 300000)
        stages_per_level.append(count)

    # Branching factor (avg stages per level increase)
    branching_factors = []
    for i in range(len(stages_per_level) - 1):
        if stages_per_level[i] > 0:
            branching_factors.append(
                round(stages_per_level[i + 1] / stages_per_level[i], 2)
            )

    return {
        "tree_levels": n_levels,
        "tree_stages_per_level": stages_per_level,
        "tree_branching_factors": branching_factors,
        "tree_node_count": N,
    }


def _extract_linear_fields(desc, units, cg) -> Dict:
    """Extract linear/stacked governance fields from stage positions."""
    N = len(units)
    is_vertical = (desc.axis == "vertical")

    if is_vertical:
        progress_sizes = [u.cy for u in units]
        cross_sizes = [u.cx for u in units]
        progress_positions = [u.y for u in units]
    else:
        progress_sizes = [u.cx for u in units]
        cross_sizes = [u.cy for u in units]
        progress_positions = [u.x for u in units]

    # Check uniformity of cross-axis sizes
    max_cross = max(cross_sizes) if cross_sizes else 0
    min_cross = min(cross_sizes) if cross_sizes else 0
    cross_uniform = (max_cross - min_cross) / max(max_cross, 1) < 0.05

    # Compute inter-stage gaps along progress axis
    gaps = []
    for i in range(N - 1):
        gap = progress_positions[i + 1] - (progress_positions[i] + progress_sizes[i])
        gaps.append(gap)
    avg_gap = sum(gaps) / len(gaps) if gaps else 0

    # If avg_gap is negative → overlap (like chevrons)
    if avg_gap < 0 and cross_uniform:
        avg_progress = sum(progress_sizes) / N if N > 0 else 1
        overlap_emu = abs(avg_gap)
        # Signal to generation: uniform cross + overlap = chevron-like
        return {
            "chevron_overlap": round(overlap_emu),
            "linear_cross_uniform": True,
            "linear_gaps": gaps,
        }

    # Check for size progression (linear taper along progress axis)
    if max_cross > 0:
        cross_ratios = [round(c / max_cross, 4) for c in cross_sizes]
    else:
        cross_ratios = [1.0] * N

    return {
        "linear_cross_uniform": cross_uniform,
        "linear_cross_ratios": cross_ratios,
        "linear_gaps": gaps,
        "linear_avg_gap": round(avg_gap),
    }


# ---------------------------------------------------------------------------
# Type-specific detectors using universal extraction (Cat 38-93)
# ---------------------------------------------------------------------------

# Category number map for all types
_TYPE_CATEGORY_MAP = {
    "list": 38, "horizontal_process": 39, "arrow_process": 41,
    "ribbon": 42, "timeline_linear": 43, "timeline_curved": 44,
    "roadmap": 45, "staircase": 46, "triangle": 50, "hourglass": 51,
    "donut_ring": 53, "pie": 54, "radial_hub_spoke": 55,
    "wheel_orbit": 56, "target": 57, "venn": 58, "petal": 59,
    "matrix": 60, "quadrant": 61, "grid_heatmap": 62,
    "hierarchy": 63, "decision_tree": 64, "flowchart": 65,
    "swimlane": 66, "sankey": 67, "network": 68, "fishbone": 69,
    "bridge": 70, "mountain": 71, "wave": 72, "spiral": 73,
    "infinity": 74, "comparison": 75, "table_infographic": 76,
    "kpi_cards": 77, "gauge": 78, "thermometer": 79, "battery": 80,
    "layer_cake": 81, "nested": 82, "callout": 83, "photo": 84,
    "device_mockup": 85, "map": 86, "calendar": 87,
    "pyramid_list": 88, "smartart": 89, "grouped_composite": 90,
    "connector_driven": 91, "custom_freeform": 92, "stacked_blocks": 93,
}


def _make_universal_detector(type_name: str):
    """Factory: create a detector that uses universal geometry extraction."""
    cat = _TYPE_CATEGORY_MAP[type_name]

    def _detector(desc, units, unit_elements, parent_grp) -> Dict:
        result = {"category": cat}
        geo = _extract_universal_geometry(
            desc, units, unit_elements, parent_grp, type_name
        )
        result.update(geo)
        return result

    _detector.__name__ = f"_detect_{type_name}"
    _detector.__doc__ = f"Universal geometry detector for {type_name} (Cat {cat})."
    return _detector


# Register all remaining types with universal extraction
for _tn in _TYPE_CATEGORY_MAP:
    if _tn not in DETECTOR_REGISTRY:
        register_detector(_tn)(_make_universal_detector(_tn))


# ---------------------------------------------------------------------------
# DLM Layer 1: Shape Genome — geometry identity + anchor points
# ---------------------------------------------------------------------------

def _normalize_path_commands(cust_geom_el) -> str:
    """Extract normalized path command signature from a custGeom element.

    Normalizes vertex coordinates to [0,1] range using pathLst dimensions,
    then serializes as a compact string for hashing/comparison.

    Returns empty string if no valid path found.
    """
    A = NS['a']
    path_el = cust_geom_el.find('{%s}pathLst/{%s}path' % (A, A))
    if path_el is None:
        return ""

    pw = int(path_el.get('w', 0))
    ph = int(path_el.get('h', 0))
    if pw <= 0 or ph <= 0:
        return ""

    cmds = []
    for child in path_el:
        tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag == 'moveTo':
            pt = child.find('{%s}pt' % A)
            if pt is not None:
                nx = round(int(pt.get('x', 0)) / pw, 4)
                ny = round(int(pt.get('y', 0)) / ph, 4)
                cmds.append(f"M{nx},{ny}")
        elif tag == 'lnTo':
            pt = child.find('{%s}pt' % A)
            if pt is not None:
                nx = round(int(pt.get('x', 0)) / pw, 4)
                ny = round(int(pt.get('y', 0)) / ph, 4)
                cmds.append(f"L{nx},{ny}")
        elif tag == 'cubicBezTo':
            pts = child.findall('{%s}pt' % A)
            coords = []
            for pt in pts:
                coords.append(round(int(pt.get('x', 0)) / pw, 4))
                coords.append(round(int(pt.get('y', 0)) / ph, 4))
            cmds.append("C" + ",".join(str(c) for c in coords))
        elif tag == 'arcTo':
            wr = child.get('wR', '0')
            hr = child.get('hR', '0')
            st = child.get('stAng', '0')
            sw = child.get('swAng', '0')
            cmds.append(f"A{wr},{hr},{st},{sw}")
        elif tag == 'close':
            cmds.append("Z")
    return "|".join(cmds)


def _get_custgeom_element(el):
    """Find custGeom element within a shape or group, searching recursively.

    Mirrors _get_prst_type's recursive search so that custGeom freeforms
    nested inside sub-groups are always found before falling back to preset
    geometry.  This is critical for mixed-geometry groups (e.g., 3D funnel
    stages that contain freeform trapezoids AND donut presets).
    """
    A = NS['a']
    P = NS['p']
    tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
    if tag == 'sp':
        sp_pr = el.find('{%s}spPr' % P)
        if sp_pr is None:
            sp_pr = el.find('{%s}spPr' % A)
        if sp_pr is not None:
            return sp_pr.find('{%s}custGeom' % A)
    elif tag == 'grpSp':
        # Recursively search all children (sub-groups and shapes)
        for child in el:
            result = _get_custgeom_element(child)
            if result is not None:
                return result
    return None


def _get_prst_type(el) -> str:
    """Get prstGeom type from a shape element, searching recursively."""
    A = NS['a']
    P = NS['p']
    tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
    if tag == 'sp':
        sp_pr = el.find('{%s}spPr' % P)
        if sp_pr is None:
            sp_pr = el.find('{%s}spPr' % A)
        if sp_pr is not None:
            prst = sp_pr.find('{%s}prstGeom' % A)
            if prst is not None:
                return prst.get('prst', '')
    elif tag == 'grpSp':
        # Check children
        for child in el:
            result = _get_prst_type(child)
            if result:
                return result
    return ''


def _analyze_geometry_identity(elements: list) -> str:
    """Compare custGeom/prstGeom across elements to determine identity mode.

    Works for ALL template types — compares path signatures across
    instances within each size class.

    Priority: custGeom (structural) always wins over prstGeom (often
    decorative) when both are present in a group.  This prevents small
    preset shapes (donuts, ovals) inside stage groups from masking the
    actual structural freeform geometry.

    Returns:
        "identical"             — all share same normalized path
        "flip_variant"          — identical modulo flipH/flipV
        "unique_per_instance"   — each has different vertices
        "preset:<type>"         — prstGeom shapes (e.g., "preset:chevron")
        "mixed"                 — mix of custom + preset
    """
    if not elements:
        return "identical"

    # Scan ALL geometry types per element, tracking both custom and preset
    prst_types = set()
    cust_sigs = []
    has_custom = False
    has_preset = False

    for el in elements:
        # Search recursively for custGeom (structural) first
        cg = _get_custgeom_element(el)
        if cg is not None:
            sig = _normalize_path_commands(cg)
            if sig:
                cust_sigs.append(sig)
                has_custom = True
                continue  # custGeom found — skip preset check for this element

        # No custGeom — check for prstGeom
        prst = _get_prst_type(el)
        if prst:
            prst_types.add(prst)
            has_preset = True

    # Structural priority: if ANY element has custGeom, classify by custom
    # geometry even if others have presets.  This handles mixed groups
    # (freeform trapezoids + donut decorations) correctly.
    if has_custom and cust_sigs:
        # Fall through to custom comparison below
        pass
    elif has_preset and not has_custom:
        if len(prst_types) == 1:
            return f"preset:{prst_types.pop()}"
        return "mixed"

    # Custom only — compare signatures
    if not cust_sigs:
        return "identical"

    unique_sigs = set(cust_sigs)
    if len(unique_sigs) == 1:
        return "identical"

    # Check if signatures differ only by coordinate flipping
    # Flip detection: normalize by sorting command coordinates
    def _flip_normalize(sig: str) -> str:
        """Normalize a path signature to be flip-invariant."""
        parts = sig.split("|")
        normalized = []
        for p in parts:
            if p and p[0] in "MLZ":
                normalized.append(p[0])
            elif p and p[0] == "C":
                normalized.append("C")
            elif p and p[0] == "A":
                normalized.append("A")
            else:
                normalized.append(p)
        return "|".join(normalized)

    flip_sigs = {_flip_normalize(s) for s in cust_sigs}
    if len(flip_sigs) == 1:
        return "flip_variant"

    return "unique_per_instance"


def _compute_geometry_hash(elements: list) -> str:
    """Compute SHA256 hash of normalized path commands across elements.

    The hash represents the canonical geometry signature for this set
    of elements, enabling fast identity comparison across templates.
    """
    sigs = []
    for el in elements:
        prst = _get_prst_type(el)
        if prst:
            sigs.append(f"prst:{prst}")
        else:
            cg = _get_custgeom_element(el)
            if cg is not None:
                sig = _normalize_path_commands(cg)
                if sig:
                    sigs.append(sig)
    combined = "||".join(sorted(sigs))
    return hashlib.sha256(combined.encode()).hexdigest()[:16]


def _extract_anchor_points(element) -> Dict[str, Tuple[float, float]]:
    """Extract named anchor points from shape geometry.

    For prstGeom: deterministic from preset type
    For custGeom: computed from path extrema

    Returns dict of normalized [0,1] coordinates within shape bbox.
    """
    A = NS['a']
    P = NS['p']
    anchors = {
        "center": (0.5, 0.5),
        "top_center": (0.5, 0.0),
        "bottom_center": (0.5, 1.0),
        "left_center": (0.0, 0.5),
        "right_center": (1.0, 0.5),
    }

    # Check for preset geometry
    prst = _get_prst_type(element)
    if prst:
        _PRESET_ANCHORS = {
            "chevron": {"tip": (1.0, 0.5), "notch": (0.0, 0.5)},
            "homePlate": {"tip": (1.0, 0.5), "notch": (0.0, 0.5)},
            "rightArrow": {"tip": (1.0, 0.5), "tail": (0.0, 0.5)},
            "leftArrow": {"tip": (0.0, 0.5), "tail": (1.0, 0.5)},
            "upArrow": {"tip": (0.5, 0.0), "tail": (0.5, 1.0)},
            "downArrow": {"tip": (0.5, 1.0), "tail": (0.5, 0.0)},
            "ellipse": {"top": (0.5, 0.0), "right": (1.0, 0.5),
                        "bottom": (0.5, 1.0), "left": (0.0, 0.5)},
            "rect": {},
            "roundRect": {},
            "trapezoid": {"top_left": (0.25, 0.0), "top_right": (0.75, 0.0)},
            "triangle": {"apex": (0.5, 0.0)},
            "pentagon": {"apex": (0.5, 0.0)},
            "hexagon": {"left_tip": (0.0, 0.5), "right_tip": (1.0, 0.5)},
        }
        extra = _PRESET_ANCHORS.get(prst, {})
        anchors.update(extra)
        return anchors

    # Custom geometry: find extrema from path commands
    cg = _get_custgeom_element(element)
    if cg is not None:
        path_el = cg.find('{%s}pathLst/{%s}path' % (A, A))
        if path_el is not None:
            pw = int(path_el.get('w', 0))
            ph = int(path_el.get('h', 0))
            if pw > 0 and ph > 0:
                xs, ys = [], []
                for child in path_el:
                    for pt in child.findall('{%s}pt' % A):
                        px = int(pt.get('x', 0)) / pw
                        py = int(pt.get('y', 0)) / ph
                        xs.append(px)
                        ys.append(py)
                if xs and ys:
                    # Find extrema points
                    max_x_idx = xs.index(max(xs))
                    min_x_idx = xs.index(min(xs))
                    min_y_idx = ys.index(min(ys))
                    max_y_idx = ys.index(max(ys))
                    anchors["tip_right"] = (round(xs[max_x_idx], 4),
                                            round(ys[max_x_idx], 4))
                    anchors["tip_left"] = (round(xs[min_x_idx], 4),
                                           round(ys[min_x_idx], 4))
                    anchors["tip_top"] = (round(xs[min_y_idx], 4),
                                          round(ys[min_y_idx], 4))
                    anchors["tip_bottom"] = (round(xs[max_y_idx], 4),
                                             round(ys[max_y_idx], 4))

    return anchors


# ---------------------------------------------------------------------------
# DLM Layer 2: Size Class Detection — universal clustering for all types
# ---------------------------------------------------------------------------

def _detect_size_classes(units, unit_elements, axis: str,
                         center=None, stage_angles=None) -> list:
    """Cluster ALL stage units by structural similarity + size.

    Works universally for all template types:
    - Radial: body petals vs accent circles (angular offset)
    - Linear: body stages vs decorative labels (axis offset)
    - Taper:  body trapezoids vs callout arrows (side alternation)
    - Grid:   data cells vs header cells (position pattern)

    Args:
        units: List of UnitInfo from LayoutDescriptor
        unit_elements: List of lxml elements (spatially ordered)
        axis: Layout axis ("vertical", "horizontal", "radial", "grid")
        center: Optional visual center dict {"x": int, "y": int} (for radial)
        stage_angles: Optional list of angular positions (for radial)

    Returns:
        List of dicts, each representing a size class:
        {
            "class_id": int,
            "label": str,           # "body", "accent", "callout", etc.
            "indices": [int],       # unit indices in this class
            "count": int,
            "avg_area": float,
            "area_ratio": float,    # relative to primary class
            "geometry_identity": str,
            "geometry_hash": str,
            "spatial_pattern": dict # type-specific pattern info
        }
    """
    N = len(units)
    if N < 1:
        return []

    # Compute area per unit
    areas = [u.cx * u.cy for u in units]

    # Cluster by area: 40% threshold (proven across templates)
    if not areas:
        return []
    max_area = max(areas)
    if max_area <= 0:
        max_area = 1

    # Sort indices by area descending
    sorted_indices = sorted(range(N), key=lambda i: -areas[i])
    clusters = []
    assigned = set()

    for seed_idx in sorted_indices:
        if seed_idx in assigned:
            continue
        seed_area = areas[seed_idx]
        cluster = [seed_idx]
        assigned.add(seed_idx)

        for other_idx in sorted_indices:
            if other_idx in assigned:
                continue
            other_area = areas[other_idx]
            # Within 40% of seed area → same class
            if seed_area > 0 and abs(other_area - seed_area) / seed_area < 0.40:
                cluster.append(other_idx)
                assigned.add(other_idx)

        clusters.append(sorted(cluster))

    # Sort clusters by avg area descending (primary = largest)
    cluster_areas = []
    for cl in clusters:
        avg = sum(areas[i] for i in cl) / len(cl) if cl else 0
        cluster_areas.append(avg)
    order = sorted(range(len(clusters)), key=lambda i: -cluster_areas[i])

    primary_avg = cluster_areas[order[0]] if order else 1

    size_classes = []
    labels = ["body", "accent", "tertiary", "quaternary", "quinary"]

    for rank, ci in enumerate(order):
        cl = clusters[ci]
        avg_area = cluster_areas[ci]

        # Analyze geometry identity for this cluster's elements
        cluster_elements = [unit_elements[i] for i in cl
                           if i < len(unit_elements)]
        geo_id = _analyze_geometry_identity(cluster_elements)
        geo_hash = _compute_geometry_hash(cluster_elements)

        # Detect spatial pattern between this cluster and primary
        spatial_pattern = {}
        if rank > 0 and axis == "radial" and center and stage_angles:
            # Angular offset between primary and this class
            primary_indices = clusters[order[0]]
            primary_angles = [stage_angles[i] for i in primary_indices
                             if i < len(stage_angles)]
            class_angles = [stage_angles[i] for i in cl
                           if i < len(stage_angles)]
            if primary_angles and class_angles:
                offsets = []
                for ca in class_angles:
                    min_diff = min(abs((ca - pa) % 360) for pa in primary_angles)
                    offsets.append(min_diff)
                spatial_pattern = {
                    "type": "angular_offset",
                    "value": round(sum(offsets) / len(offsets), 2),
                    "offsets": [round(o, 2) for o in offsets],
                }
        elif rank > 0 and axis in ("vertical", "horizontal"):
            # Cross-axis offset detection
            primary_indices = clusters[order[0]]
            if axis == "vertical":
                primary_xs = [units[i].x + units[i].cx // 2
                             for i in primary_indices]
                class_xs = [units[i].x + units[i].cx // 2 for i in cl]
                if primary_xs and class_xs:
                    avg_primary_x = sum(primary_xs) / len(primary_xs)
                    sides = ["left" if x < avg_primary_x else "right"
                            for x in class_xs]
                    if len(set(sides)) == 1:
                        spatial_pattern = {
                            "type": "single_side",
                            "side": sides[0],
                        }
                    elif len(cl) >= 2:
                        # Check alternating L/R
                        alternating = all(
                            sides[i] != sides[i + 1]
                            for i in range(len(sides) - 1)
                        ) if len(sides) >= 2 else False
                        if alternating:
                            spatial_pattern = {
                                "type": "alternating_lr",
                                "sides": sides,
                            }
                        else:
                            spatial_pattern = {
                                "type": "mixed_sides",
                                "sides": sides,
                            }
            else:
                primary_ys = [units[i].y + units[i].cy // 2
                             for i in primary_indices]
                class_ys = [units[i].y + units[i].cy // 2 for i in cl]
                if primary_ys and class_ys:
                    avg_primary_y = sum(primary_ys) / len(primary_ys)
                    sides = ["above" if y < avg_primary_y else "below"
                            for y in class_ys]
                    if len(cl) >= 2:
                        alternating = all(
                            sides[i] != sides[i + 1]
                            for i in range(len(sides) - 1)
                        ) if len(sides) >= 2 else False
                        spatial_pattern = {
                            "type": "alternating_tb" if alternating else "mixed_sides",
                            "sides": sides,
                        }

        label = labels[rank] if rank < len(labels) else f"class_{rank}"
        size_classes.append({
            "class_id": rank,
            "label": label,
            "indices": cl,
            "count": len(cl),
            "avg_area": round(avg_area, 0),
            "area_ratio": round(avg_area / primary_avg, 4) if primary_avg > 0 else 1.0,
            "geometry_identity": geo_id,
            "geometry_hash": geo_hash,
            "spatial_pattern": spatial_pattern,
        })

    return size_classes


def _detect_interleave_pattern(size_classes: list, axis: str) -> str:
    """Determine the interleave pattern between size classes.

    Returns one of:
    - "none"                    — single size class
    - "equal_count_alternating" — body + accent, same count, interleaved
    - "hub_spoke"               — one hub + multiple spokes
    - "alternating_lr"          — left/right alternation (funnel callouts)
    - "header_body"             — header row + body rows (grid)
    """
    if len(size_classes) <= 1:
        return "none"

    primary = size_classes[0]
    secondary = size_classes[1]

    # Equal count → alternating
    if primary["count"] == secondary["count"]:
        sp = secondary.get("spatial_pattern", {})
        if sp.get("type") == "angular_offset":
            return "equal_count_alternating"
        if sp.get("type") == "alternating_lr":
            return "alternating_lr"
        return "equal_count_alternating"

    # Hub-spoke: 1 center + N around it
    if secondary["count"] == 1 and primary["count"] >= 3:
        return "hub_spoke"

    # Grid headers: secondary count matches grid column count
    if axis == "grid" and secondary["count"] < primary["count"]:
        return "header_body"

    # L/R callouts on taper
    sp = secondary.get("spatial_pattern", {})
    if sp.get("type") == "alternating_lr":
        return "alternating_lr"

    return "none"


# ---------------------------------------------------------------------------
# DLM Layer 3: Scale Contract — invariants vs flexibles
# ---------------------------------------------------------------------------

def _learn_scale_contract(size_classes: list, units, axis: str,
                          interleave_pattern: str) -> dict:
    """Compute the scale contract: what's invariant vs flexible when N changes.

    Returns:
        {
            "invariants": {
                "class_area_ratios": {"0:1": 2.13},
                "class_aspect_ratios": {"0": 1.0, "1": 1.0},
                "interleave_rule": True/False,
                "shape_proportions": "preserve"
            },
            "flexibles": {
                "count_rule": "proportional"|"direct"|"fixed",
                "spacing_rule": "uniform"|"proportional",
                "radius_rule": "preserve"|"scale",
                "gap_rule": "elastic"|"fixed"
            }
        }
    """
    invariants = {
        "shape_proportions": "preserve",
    }
    flexibles = {}

    # Area ratios between classes
    if len(size_classes) >= 2:
        area_ratios = {}
        primary = size_classes[0]
        for sc in size_classes[1:]:
            key = f"0:{sc['class_id']}"
            area_ratios[key] = round(primary["area_ratio"] / sc["area_ratio"], 4) \
                if sc["area_ratio"] > 0 else 1.0
        invariants["class_area_ratios"] = area_ratios

    # Aspect ratios per class
    aspect_ratios = {}
    for sc in size_classes:
        indices = sc["indices"]
        if indices and len(units) > max(indices):
            aspects = []
            for i in indices:
                if i < len(units):
                    u = units[i]
                    if u.cy > 0:
                        aspects.append(round(u.cx / u.cy, 4))
            if aspects:
                aspect_ratios[str(sc["class_id"])] = round(
                    sum(aspects) / len(aspects), 4)
    if aspect_ratios:
        invariants["class_aspect_ratios"] = aspect_ratios

    # Interleave rule
    invariants["interleave_rule"] = interleave_pattern != "none"

    # Count rule
    if len(size_classes) >= 2:
        primary = size_classes[0]
        secondary = size_classes[1]
        if primary["count"] == secondary["count"]:
            flexibles["count_rule"] = "proportional"
        elif secondary["count"] == 1:
            flexibles["count_rule"] = "fixed"
        else:
            flexibles["count_rule"] = "proportional"
    else:
        flexibles["count_rule"] = "direct"

    # Spacing/gap rule
    if axis == "radial":
        flexibles["spacing_rule"] = "uniform"
        flexibles["radius_rule"] = "preserve"
    elif axis in ("vertical", "horizontal"):
        # Compute gap uniformity
        if len(units) >= 2:
            if axis == "vertical":
                gaps = [units[i + 1].y - (units[i].y + units[i].cy)
                        for i in range(len(units) - 1)]
            else:
                gaps = [units[i + 1].x - (units[i].x + units[i].cx)
                        for i in range(len(units) - 1)]
            if gaps:
                mean_gap = sum(gaps) / len(gaps) if gaps else 0
                gap_cv = (sum((g - mean_gap) ** 2 for g in gaps) / len(gaps)) ** 0.5 \
                    / abs(mean_gap) if mean_gap != 0 else 0
                flexibles["gap_rule"] = "elastic"
                flexibles["gap_natural"] = round(mean_gap, 0)
                flexibles["gap_cv"] = round(gap_cv, 4)
            else:
                flexibles["gap_rule"] = "elastic"
        else:
            flexibles["gap_rule"] = "elastic"
        flexibles["spacing_rule"] = "uniform"
    else:
        flexibles["spacing_rule"] = "uniform"
        flexibles["gap_rule"] = "elastic"

    return {
        "invariants": invariants,
        "flexibles": flexibles,
    }


def _get_child_centers(unit, el, axis: str):
    """Get ALL custGeom children's cross-axis centers in BOTH spaces.

    For opaque groups (non-identity transform), internal companion shapes
    like callout icons inflate the group bounding box. This function returns
    centers of ALL custGeom children so the caller can determine which set
    is structurally consistent across groups.

    Returns list of dicts with:
      - "slide": slide-space cross-axis center
      - "child": child-space cross-axis center (needed for generation positioning)
    Returns empty list if no custGeom children found or identity transform.
    """
    A = NS['a']
    P = NS['p']

    # Only applies to groups with non-identity transforms
    tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
    if tag != 'grpSp':
        return []
    if unit.ch_cx == unit.cx and unit.ch_cy == unit.cy:
        return []  # Identity transform — bbox center is accurate

    is_vertical = (axis == "vertical")

    # Coordinate transform parameters
    if is_vertical:
        ch_off = unit.ch_x
        ch_ext = max(1, unit.ch_cx)
        grp_off = unit.x
        grp_ext = unit.cx
    else:
        ch_off = unit.ch_y
        ch_ext = max(1, unit.ch_cy)
        grp_off = unit.y
        grp_ext = unit.cy

    centers = []
    for child in el:
        child_tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if child_tag not in ('sp', 'grpSp'):
            continue

        # Only consider children with custGeom (structural geometry)
        if _get_custgeom_element(child) is None:
            continue

        # Read child's xfrm in child space
        if child_tag == 'grpSp':
            xfrm = child.find('{%s}grpSpPr/{%s}xfrm' % (P, A))
        else:
            xfrm = child.find('{%s}spPr/{%s}xfrm' % (P, A))
            if xfrm is None:
                xfrm = child.find('{%s}spPr/{%s}xfrm' % (A, A))
        if xfrm is None:
            continue

        off = xfrm.find('{%s}off' % A)
        ext = xfrm.find('{%s}ext' % A)
        if off is None or ext is None:
            continue

        cx = int(ext.get('cx', 0))
        cy = int(ext.get('cy', 0))
        x = int(off.get('x', 0))
        y = int(off.get('y', 0))

        if is_vertical:
            child_center = x + cx // 2
        else:
            child_center = y + cy // 2

        # Map to slide space
        slide_center = grp_off + round(
            (child_center - ch_off) * grp_ext / ch_ext)
        centers.append({"slide": slide_center, "child": child_center})

    return centers


def _learn_cross_axis_rule(units, axis: str,
                           unit_elements=None) -> dict:
    """Learn the cross-axis positioning RULE from source stage positions.

    Normalizes at intake: stores both absolute EMU values (for same-slide
    reconstruction) AND fractional values relative to the total cross-axis
    span (the true invariant that generalizes across slide sizes).

    When unit_elements is provided, computes STRUCTURAL centers from the
    primary geometry shapes inside opaque groups, ignoring internal
    companions (callouts, icons) that inflate the bounding box. This
    prevents misclassifying centered funnels as "alternating_offset".

    Rule types:
      - "centered": all stages share one center
      - "alternating_offset": period-2 oscillation around a spine
      - "monotonic_offset": progressive drift (e.g., perspective)
      - "fixed_positions": no clear rule — replay source positions

    Works for ALL template types: funnels, staggered grids, zigzag layouts.
    """
    N = len(units)
    if N < 2:
        return {"type": "centered"}

    is_vertical = (axis == "vertical")

    # Compute centers: prefer structural (primary geometry) over bbox.
    # For opaque groups with multiple custGeom children (e.g., funnel
    # trapezoid + callout icon), we collect ALL children's centers and
    # pick the set with minimum cross-group variance. The structural
    # shapes (the actual funnel) will be nearly identical across groups,
    # while callouts will vary wildly (alternating L/R).
    all_child_centers = []  # list of lists: [group_i][child_j]
    has_multi_child = False
    for i, u in enumerate(units):
        if unit_elements and i < len(unit_elements):
            child_centers = _get_child_centers(u, unit_elements[i], axis)
            if len(child_centers) > 1:
                has_multi_child = True
            all_child_centers.append(child_centers)
        else:
            all_child_centers.append([])

    # structural_child_centers: per-source-stage child-space center of the
    # primary structural shape.  Needed at generation time to position
    # opaque groups so the structural shape (not the bbox) lands at the
    # desired slide-space center.
    structural_child_centers = None  # list of int or None

    if has_multi_child:
        # Find which child index has the minimum variance across groups
        # (that's the structural shape, not the callout)
        max_children = max(len(cc) for cc in all_child_centers)
        best_variance = float('inf')
        best_centers = None
        best_child_idx = 0
        for ci in range(max_children):
            candidate = []
            for i, cc in enumerate(all_child_centers):
                if ci < len(cc):
                    candidate.append(cc[ci]["slide"])
                else:
                    if is_vertical:
                        candidate.append(units[i].x + units[i].cx // 2)
                    else:
                        candidate.append(units[i].y + units[i].cy // 2)
            mean_c = sum(candidate) / len(candidate)
            variance = sum((c - mean_c) ** 2 for c in candidate) / len(candidate)
            if variance < best_variance:
                best_variance = variance
                best_centers = candidate
                best_child_idx = ci
        centers = best_centers
        # Extract child-space centers for the winning child index
        structural_child_centers = []
        for i, cc in enumerate(all_child_centers):
            if best_child_idx < len(cc):
                structural_child_centers.append(cc[best_child_idx]["child"])
            else:
                structural_child_centers.append(None)
    else:
        # Single child or no structural children: use whatever we have
        centers = []
        structural_child_centers = []
        for i, u in enumerate(units):
            cc = all_child_centers[i] if i < len(all_child_centers) else []
            if cc:
                centers.append(cc[0]["slide"])
                structural_child_centers.append(cc[0]["child"])
            elif is_vertical:
                centers.append(u.x + u.cx // 2)
                structural_child_centers.append(None)
            else:
                centers.append(u.y + u.cy // 2)
                structural_child_centers.append(None)

    if is_vertical:
        sizes = [u.cx for u in units]
        positions = [u.x for u in units]
    else:
        sizes = [u.cy for u in units]
        positions = [u.y for u in units]

    # Compute the total cross-axis span for normalization
    if is_vertical:
        all_lefts = [u.x for u in units]
        all_rights = [u.x + u.cx for u in units]
    else:
        all_lefts = [u.y for u in units]
        all_rights = [u.y + u.cy for u in units]
    cross_span_min = min(all_lefts)
    cross_span_max = max(all_rights)
    cross_span = max(1, cross_span_max - cross_span_min)

    # Helper: attach structural_child_centers if opaque groups were analyzed
    def _add_structural(result):
        if structural_child_centers and any(c is not None for c in structural_child_centers):
            result["structural_child_centers"] = structural_child_centers
        return result

    # Check if all centered (within 5% of mean center)
    mean_center = sum(centers) / N
    max_size = max(sizes) if sizes else 1
    if max_size > 0 and all(abs(c - mean_center) / max_size < 0.05 for c in centers):
        center_frac = round((mean_center - cross_span_min) / cross_span, 4)
        return _add_structural({
            "type": "centered", "center": round(mean_center),
            "center_frac": center_frac,
            "cross_span_min": cross_span_min,
            "cross_span": cross_span,
        })

    # Check for period-2 alternation
    if N >= 3:
        evens = centers[0::2]
        odds = centers[1::2]
        even_avg = sum(evens) / len(evens) if evens else 0
        odd_avg = sum(odds) / len(odds) if odds else 0
        even_spread = max(abs(v - even_avg) for v in evens) if evens else 0
        odd_spread = max(abs(v - odd_avg) for v in odds) if odds else 0

        # Alternating if: even/odd groups are internally consistent AND separated
        separation = abs(even_avg - odd_avg)
        max_spread = max(even_spread, odd_spread)
        if separation > 0 and max_spread / separation < 0.3:
            spine = round((even_avg + odd_avg) / 2)
            offset = round(separation / 2)
            sign_pattern = [1, -1] if even_avg > odd_avg else [-1, 1]

            # Normalized fractions (the true invariants)
            spine_frac = round((spine - cross_span_min) / cross_span, 4)
            offset_frac = round(offset / cross_span, 4)

            return _add_structural({
                "type": "alternating_offset",
                "spine": spine,
                "offset": offset,
                "sign_pattern": sign_pattern,
                # Normalized: invariant across slide sizes
                "spine_frac": spine_frac,
                "offset_frac": offset_frac,
                "cross_span_min": cross_span_min,
                "cross_span": cross_span,
            })

    # Monotonic drift check
    diffs = [centers[i + 1] - centers[i] for i in range(N - 1)]
    if all(d >= 0 for d in diffs) or all(d <= 0 for d in diffs):
        start_frac = round((centers[0] - cross_span_min) / cross_span, 4)
        end_frac = round((centers[-1] - cross_span_min) / cross_span, 4)
        return _add_structural({
            "type": "monotonic_offset",
            "start": centers[0], "end": centers[-1],
            "start_frac": start_frac, "end_frac": end_frac,
            "cross_span_min": cross_span_min,
            "cross_span": cross_span,
        })

    # No clear rule — store source positions for tiling fallback
    return _add_structural({"type": "fixed_positions", "positions": centers})


# ---------------------------------------------------------------------------
# Phase 9: Color Progression Detection
# ---------------------------------------------------------------------------

def _resolve_scheme_to_hex(scheme_val: str) -> Optional[str]:
    """Resolve a scheme color name (e.g., 'accent1') to 6-char hex.

    Tries the enhanced_extraction theme resolver first, falls back to defaults.
    """
    _SCHEME_DEFAULTS = {
        'accent1': '4472C4', 'accent2': 'ED7D31', 'accent3': 'A5A5A5',
        'accent4': 'FFC000', 'accent5': '5B9BD5', 'accent6': '70AD47',
        'dk1': '000000', 'dk2': '44546A', 'lt1': 'FFFFFF', 'lt2': 'E7E6E6',
        'bg1': 'FFFFFF', 'bg2': 'E7E6E6', 'tx1': '000000', 'tx2': '44546A',
    }
    try:
        from enhanced_extraction import get_theme_color
        resolved = get_theme_color(scheme_val)
        if resolved and len(resolved) == 6:
            return resolved.upper()
    except Exception:
        pass
    result = _SCHEME_DEFAULTS.get(scheme_val)
    return result.upper() if result else None


def _extract_primary_fill_color(el) -> Optional[str]:
    """Extract the primary fill color from an element as a 6-char hex string.

    Searches solidFill and first gradient stop in spPr/grpSpPr.
    Returns None if no fill color found.
    """
    A = NS['a']
    P = NS['p']

    # Search paths for fill: direct spPr, grpSpPr, or child shapes
    fill_containers = []
    for pr_tag in ('spPr', 'grpSpPr'):
        for ns_uri in (P, A):
            pr = el.find('{%s}%s' % (ns_uri, pr_tag))
            if pr is not None:
                fill_containers.append(pr)

    # If this is a group, try first child shape's spPr
    if not fill_containers:
        for child in el:
            ctag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
            if ctag == 'sp':
                for ns_uri in (P, A):
                    pr = child.find('{%s}spPr' % ns_uri)
                    if pr is not None:
                        fill_containers.append(pr)
                if fill_containers:
                    break

    for pr in fill_containers:
        # Try solidFill first
        solid = pr.find('{%s}solidFill' % A)
        if solid is not None:
            srgb = solid.find('{%s}srgbClr' % A)
            if srgb is not None:
                val = srgb.get('val', '')
                if len(val) == 6:
                    return val.upper()
            scheme = solid.find('{%s}schemeClr' % A)
            if scheme is not None:
                # Return scheme ref as-is for now; caller resolves
                return 'scheme:' + scheme.get('val', '')

        # Try first gradient stop
        grad = pr.find('{%s}gradFill' % A)
        if grad is not None:
            gs_lst = grad.find('{%s}gsLst' % A)
            if gs_lst is not None:
                stops = gs_lst.findall('{%s}gs' % A)
                if stops:
                    srgb = stops[0].find('{%s}srgbClr' % A)
                    if srgb is not None:
                        val = srgb.get('val', '')
                        if len(val) == 6:
                            return val.upper()
                    scheme = stops[0].find('{%s}schemeClr' % A)
                    if scheme is not None:
                        return 'scheme:' + scheme.get('val', '')

    return None


def _hex_to_hsl(hex_color: str):
    """Convert 6-char hex to (h, s, l) with h in [0,360], s/l in [0,100]."""
    r = int(hex_color[0:2], 16) / 255.0
    g = int(hex_color[2:4], 16) / 255.0
    b = int(hex_color[4:6], 16) / 255.0
    mx = max(r, g, b)
    mn = min(r, g, b)
    l = (mx + mn) / 2.0

    if mx == mn:
        h = s = 0.0
    else:
        d = mx - mn
        s = d / (2.0 - mx - mn) if l > 0.5 else d / (mx + mn)
        if mx == r:
            h = (g - b) / d + (6.0 if g < b else 0.0)
        elif mx == g:
            h = (b - r) / d + 2.0
        else:
            h = (r - g) / d + 4.0
        h /= 6.0

    return (h * 360, s * 100, l * 100)


def _hsl_to_hex(h: float, s: float, l: float) -> str:
    """Convert HSL (h=0-360, s=0-100, l=0-100) to 6-char hex."""
    h = h % 360
    s = s / 100.0
    l = l / 100.0
    if s == 0:
        v = int(l * 255)
        return f'{v:02X}{v:02X}{v:02X}'

    def _hue2rgb(p, q, t):
        if t < 0: t += 1
        if t > 1: t -= 1
        if t < 1/6: return p + (q - p) * 6 * t
        if t < 1/2: return q
        if t < 2/3: return p + (q - p) * (2/3 - t) * 6
        return p

    q = l * (1 + s) if l < 0.5 else l + s - l * s
    p = 2 * l - q
    r = int(_hue2rgb(p, q, h / 360 + 1/3) * 255)
    g = int(_hue2rgb(p, q, h / 360) * 255)
    b = int(_hue2rgb(p, q, h / 360 - 1/3) * 255)
    return f'{min(255,max(0,r)):02X}{min(255,max(0,g)):02X}{min(255,max(0,b)):02X}'


def _detect_color_progression(unit_elements: list) -> dict:
    """Detect per-stage color progression across unit elements.

    Analyzes fill colors in stage order and classifies the progression as:
    - fixed: all same color
    - darkening: luminance decreases monotonically
    - lightening: luminance increases monotonically
    - hue_rotation: hue shifts consistently
    - palette_cycle: repeating color pattern
    - custom: no detectable pattern (stores raw list)

    Returns dict with type, params, and raw color_sequence.
    """
    colors = []
    for el in unit_elements:
        c = _extract_primary_fill_color(el)
        if c and not c.startswith('scheme:'):
            colors.append(c)
        elif c and c.startswith('scheme:'):
            # C6 Fix: Resolve scheme colors to RGB hex
            resolved = _resolve_scheme_to_hex(c[7:])  # strip 'scheme:' prefix
            colors.append(resolved)  # may be None if unresolvable
        else:
            colors.append(None)

    # Filter to only resolved hex colors
    resolved = [(i, c) for i, c in enumerate(colors) if c is not None]
    if len(resolved) < 2:
        return {"type": "fixed", "params": {}, "color_sequence": colors}

    hex_colors = [c for _, c in resolved]

    # Check if all same
    if len(set(hex_colors)) == 1:
        return {"type": "fixed", "params": {}, "color_sequence": colors}

    # Convert to HSL
    hsls = [_hex_to_hsl(c) for c in hex_colors]
    lums = [hsl[2] for hsl in hsls]
    hues = [hsl[0] for hsl in hsls]

    n = len(hsls)

    # Check darkening: luminance decreases monotonically (within tolerance)
    lum_diffs = [lums[i+1] - lums[i] for i in range(n-1)]
    if all(d < 1.0 for d in lum_diffs):  # all decreasing or flat
        total_drop = lums[0] - lums[-1]
        if total_drop > 5.0:  # meaningful darkening
            avg_step = total_drop / (n - 1)
            ratio = avg_step / max(lums[0], 1.0)
            return {
                "type": "darkening",
                "params": {"ratio": round(ratio, 4), "start_l": round(lums[0], 2)},
                "color_sequence": colors,
            }

    # Check lightening: luminance increases monotonically
    if all(d > -1.0 for d in lum_diffs):  # all increasing or flat
        total_rise = lums[-1] - lums[0]
        if total_rise > 5.0:
            avg_step = total_rise / (n - 1)
            ratio = avg_step / max(100.0 - lums[0], 1.0)
            return {
                "type": "lightening",
                "params": {"ratio": round(ratio, 4), "start_l": round(lums[0], 2)},
                "color_sequence": colors,
            }

    # Check hue rotation: consistent hue shift
    hue_diffs = []
    for i in range(n - 1):
        diff = hues[i+1] - hues[i]
        # Normalize to [-180, 180]
        if diff > 180: diff -= 360
        if diff < -180: diff += 360
        hue_diffs.append(diff)

    if hue_diffs:
        mean_hue_step = sum(hue_diffs) / len(hue_diffs)
        if abs(mean_hue_step) > 5.0:  # meaningful rotation
            variance = sum((d - mean_hue_step) ** 2 for d in hue_diffs) / len(hue_diffs)
            if variance < 400:  # reasonably consistent (std < 20 degrees)
                return {
                    "type": "hue_rotation",
                    "params": {
                        "hue_step": round(mean_hue_step, 2),
                        "start_h": round(hues[0], 2),
                        "start_s": round(hsls[0][1], 2),
                        "start_l": round(hsls[0][2], 2),
                    },
                    "color_sequence": colors,
                }

    # Check palette cycle: repeating pattern
    for cycle_len in range(1, n // 2 + 1):
        cycle = hex_colors[:cycle_len]
        is_cycle = True
        for i in range(cycle_len, n):
            if hex_colors[i] != cycle[i % cycle_len]:
                is_cycle = False
                break
        if is_cycle:
            return {
                "type": "palette_cycle",
                "params": {"cycle_colors": cycle, "cycle_length": cycle_len},
                "color_sequence": colors,
            }

    # Custom: no detected pattern
    return {"type": "custom", "params": {}, "color_sequence": colors}


def _compute_layout_capacity(units, axis: str, stage_angles=None) -> dict:
    """Phase 10A: Compute how many stages the current layout can hold.

    Returns capacity dict with max_linear_stages, min_stage_area_pct, and
    preferred_aspect_ratio for grid restructuring.
    """
    if not units or len(units) < 2:
        return {"max_linear_stages": 50, "preferred_aspect_ratio": 1.5,
                "min_stage_area_pct": 0.015}

    slide_area = SLIDE_CX * SLIDE_CY

    if axis in ("horizontal", "vertical"):
        is_vert = (axis == "vertical")
        # Progress-axis dimension and available space
        if is_vert:
            stage_sizes = [u.cy for u in units]
            available = SLIDE_CY
            min_readable = max(s for s in stage_sizes) * 0.4  # 40% of source
        else:
            stage_sizes = [u.cx for u in units]
            available = SLIDE_CX
            min_readable = max(s for s in stage_sizes) * 0.4

        avg_size = sum(stage_sizes) / len(stage_sizes)
        min_size = max(min_readable, avg_size * 0.4)
        max_stages = int(available / min_size) if min_size > 0 else 50
        max_stages = max(max_stages, len(units))  # at least source count

        # Preferred aspect ratio for grid fallback
        ar = SLIDE_CX / SLIDE_CY  # ~1.78
        preferred_ar = ar if is_vert else 1.0 / ar

    elif axis == "radial":
        if stage_angles and len(stage_angles) >= 2:
            # Minimum angular span between stages
            sorted_angles = sorted(stage_angles)
            min_gap = min(sorted_angles[i+1] - sorted_angles[i]
                         for i in range(len(sorted_angles) - 1))
            # Also check wrap-around gap
            wrap_gap = 360 - (sorted_angles[-1] - sorted_angles[0])
            min_gap = min(min_gap, wrap_gap)
            min_angular_span = max(min_gap * 0.5, 15)  # at least 15 degrees
            max_stages = int(360 / min_angular_span)
        else:
            max_stages = 16  # conservative default for radial
        preferred_ar = 1.0  # radial → square-ish grid
    else:
        max_stages = 50
        preferred_ar = 1.5

    # Minimum stage area as percentage of slide
    areas = [u.cx * u.cy for u in units]
    min_area_pct = min(areas) / slide_area if areas else 0.015
    min_area_pct = max(0.01, min_area_pct * 0.4)  # 40% of smallest source stage

    return {
        "max_linear_stages": max_stages,
        "preferred_aspect_ratio": round(preferred_ar, 3),
        "min_stage_area_pct": round(min_area_pct, 4),
    }


def compute_design_language(units, unit_elements, axis: str,
                            center=None, stage_angles=None) -> dict:
    """Top-level entry point: compute the full design language model.

    Called during learn() to populate canonical_geometry["design_language"].

    Args:
        units: List of UnitInfo from LayoutDescriptor
        unit_elements: List of lxml elements (spatially ordered)
        axis: Layout axis string
        center: Optional visual center {"x": int, "y": int}
        stage_angles: Optional list of angular positions

    Returns:
        Complete design_language dict for storage in canonical_geometry.
    """
    size_classes = _detect_size_classes(
        units, unit_elements, axis,
        center=center, stage_angles=stage_angles)

    interleave_pattern = _detect_interleave_pattern(size_classes, axis)

    scale_contract = _learn_scale_contract(
        size_classes, units, axis, interleave_pattern)

    # Learn cross-axis positioning rule (generalized, not discrete)
    # Pass unit_elements so opaque groups use structural center, not bbox
    cross_axis_rule = _learn_cross_axis_rule(units, axis,
                                             unit_elements=unit_elements)

    # Determine orientation source
    has_unique = any(sc["geometry_identity"] == "unique_per_instance"
                     for sc in size_classes)
    orientation_source = "geometry_identity" if has_unique else "bbox_aspect"

    # Serialize size classes (strip indices for compact storage)
    sc_data = []
    for sc in size_classes:
        entry = {
            "class_id": sc["class_id"],
            "label": sc["label"],
            "count": sc["count"],
            "geometry_identity": sc["geometry_identity"],
            "geometry_hash": sc["geometry_hash"],
            "avg_area_ratio": sc["area_ratio"],
        }
        if sc["spatial_pattern"]:
            entry["spatial_pattern"] = sc["spatial_pattern"]
        sc_data.append(entry)

    # Phase 9: Detect color progression across stages
    color_prog = _detect_color_progression(unit_elements)

    # Phase 10A: Compute layout capacity
    capacity = _compute_layout_capacity(units, axis, stage_angles)

    return {
        "size_classes": sc_data,
        "interleave_pattern": interleave_pattern,
        "scale_contract": scale_contract,
        "cross_axis_rule": cross_axis_rule,
        "orientation_source": orientation_source,
        "color_progression": color_prog,
        "capacity": capacity,
        "_raw_size_classes": size_classes,  # transient, not serialized to JSON
    }


# ---------------------------------------------------------------------------
# DLM Layer 5: ML Feature Extraction — Design Language features (12 new)
# ---------------------------------------------------------------------------

def extract_dl_features(design_language: dict, units) -> dict:
    """Extract 12 design language features for ML training.

    These extend the existing 54-feature vector with DLM-specific signals.

    Returns dict with keys prefixed "dl_" for integration into feature vector.
    """
    size_classes = design_language.get("size_classes", [])
    sc = design_language.get("scale_contract", {})
    flexibles = sc.get("flexibles", {})

    n_classes = len(size_classes)
    primary_count = size_classes[0]["count"] if size_classes else 0
    secondary_count = size_classes[1]["count"] if n_classes >= 2 else 0
    class_area_ratio = 1.0
    if n_classes >= 2:
        ratios = sc.get("invariants", {}).get("class_area_ratios", {})
        if ratios:
            class_area_ratio = list(ratios.values())[0]

    # Interleave type encoding
    _INTERLEAVE_MAP = {
        "none": 0, "equal_count_alternating": 1,
        "hub_spoke": 2, "alternating_lr": 3, "header_body": 4,
    }
    interleave_type = _INTERLEAVE_MAP.get(
        design_language.get("interleave_pattern", "none"), 0)

    # Geometry identity encoding
    _GEO_ID_MAP = {
        "identical": 0, "flip_variant": 1, "unique_per_instance": 2,
        "mixed": 4,
    }
    geo_id_mode = 3  # preset default
    if size_classes:
        gid = size_classes[0].get("geometry_identity", "identical")
        if gid.startswith("preset:"):
            geo_id_mode = 3
        else:
            geo_id_mode = _GEO_ID_MAP.get(gid, 4)

    # Angular offsets (radial only)
    angular_offset_mean = 0.0
    angular_offset_cv = 0.0
    if n_classes >= 2:
        sp = size_classes[1].get("spatial_pattern", {})
        if sp.get("type") == "angular_offset":
            offsets = sp.get("offsets", [])
            if offsets:
                angular_offset_mean = sum(offsets) / len(offsets)
                if angular_offset_mean > 0:
                    var = sum((o - angular_offset_mean) ** 2 for o in offsets) / len(offsets)
                    angular_offset_cv = var ** 0.5 / angular_offset_mean

    # Gap statistics
    gap_natural_mean = flexibles.get("gap_natural", 0)
    gap_cv = flexibles.get("gap_cv", 0)

    # Symmetry score: how symmetric is the layout?
    symmetry_score = 0.0
    if len(units) >= 2:
        # Use centroid positions relative to layout center
        all_x = [u.x + u.cx // 2 for u in units]
        all_y = [u.y + u.cy // 2 for u in units]
        cx_mid = (min(all_x) + max(all_x)) / 2
        cy_mid = (min(all_y) + max(all_y)) / 2
        # Measure how well positions mirror around center
        dists = sorted([math.sqrt((x - cx_mid) ** 2 + (y - cy_mid) ** 2)
                        for x, y in zip(all_x, all_y)])
        if len(dists) >= 2:
            # Compare sorted distances — symmetric layouts have paired distances
            pairs = list(zip(dists, dists[::-1]))
            if pairs:
                max_d = max(d1 for d1, _ in pairs) or 1
                sym_errors = [abs(d1 - d2) / max_d for d1, d2 in pairs]
                symmetry_score = max(0, 1.0 - sum(sym_errors) / len(sym_errors))

    return {
        "dl_n_size_classes": n_classes,
        "dl_primary_class_count": primary_count,
        "dl_secondary_class_count": secondary_count,
        "dl_class_area_ratio": round(class_area_ratio, 4),
        "dl_interleave_type": interleave_type,
        "dl_geometry_identity_mode": geo_id_mode,
        "dl_angular_offset_mean": round(angular_offset_mean, 4),
        "dl_angular_offset_cv": round(angular_offset_cv, 4),
        "dl_gap_natural_mean": round(gap_natural_mean, 0),
        "dl_gap_cv": round(gap_cv, 4),
        "dl_anchor_distance_ratio": 0.0,  # populated by relationship learner
        "dl_symmetry_score": round(symmetry_score, 4),
    }
