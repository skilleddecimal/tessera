#!/usr/bin/env python3
"""Generate Excel spreadsheet of all Template Genome fields.

Complete OOXML-aware genome covering every possible PowerPoint element,
property, and relationship needed for arbitrary template roundtrip fidelity.

v3 — Expanded to 30+ categories with full OPC package fidelity, deep text/fill/
effect/geometry minutiae, presentation-wide properties, embedded fonts,
SmartArt preservation, strict/transitional compat, and extension payloads.
"""

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from pathlib import Path

# Color fills for M/A/U/R classification
FILLS = {
    "M": PatternFill(start_color="FFE0E0", end_color="FFE0E0", fill_type="solid"),  # Red - Mandatory
    "A": PatternFill(start_color="E0FFE0", end_color="E0FFE0", fill_type="solid"),  # Green - Auto
    "U": PatternFill(start_color="FFE8D0", end_color="FFE8D0", fill_type="solid"),  # Orange - User
    "R": PatternFill(start_color="E8E0FF", end_color="E8E0FF", fill_type="solid"),  # Purple - Raw
}

HEADER_FILL = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
CAT_FILL = PatternFill(start_color="D6E4F0", end_color="D6E4F0", fill_type="solid")
CAT_FONT = Font(name="Calibri", size=12, bold=True)
THIN_BORDER = Border(
    left=Side(style="thin"), right=Side(style="thin"),
    top=Side(style="thin"), bottom=Side(style="thin"),
)

# ══════════════════════════════════════════════════════════════════════════════
# COMPLETE TEMPLATE GENOME — v3
# ══════════════════════════════════════════════════════════════════════════════
# M = Mandatory (blocks Apply & Learn until populated)
# A = Auto-detected (system fills, user can override)
# U = User-annotated (UI prompts when auto-detect fails)
# R = Raw preserved (for roundtrip fidelity and fallback)

GENOME = [

    # ══════════════════════════════════════════════════════════════════════════
    # 1. PACKAGE / OPC FIDELITY
    # ══════════════════════════════════════════════════════════════════════════
    ("1. PACKAGE / OPC FIDELITY", [
        # ── Part identity ──
        ("presentation_part_path", "str", "R", "Path of presentation.xml inside package (e.g. ppt/presentation.xml)", "Not in DB", "Phase 8"),
        ("slide_part_path", "str", "R", "Path of this slide's part inside package (e.g. ppt/slides/slide1.xml)", "Not in DB", "Phase 8"),
        ("slide_rel_path", "str", "R", "Path to slide's .rels file (e.g. ppt/slides/_rels/slide1.xml.rels)", "Not in DB", "Phase 8"),
        ("content_type", "str", "R", "Content type from [Content_Types].xml for this slide part", "Not in DB", "Phase 8"),
        ("relationship_id", "str", "M", "rId of slide relationship in presentation.xml.rels — required for valid package rebuild", "Not in DB", "Phase 8"),
        ("slide_id", "int", "M", "Unique numeric slide ID in presentation.xml <p:sldIdLst> — required for valid package", "Not in DB", "Phase 8"),
        ("package_order", "int", "A", "1-based position of this slide in the deck", "Not in DB", "Phase 8"),
        # ── Package-wide metadata ──
        ("core_properties", "Dict", "R", "docProps/core.xml: title, creator, modified, etc.", "Not in DB", "Phase 8"),
        ("app_properties", "Dict", "R", "docProps/app.xml: application, company, slide count, etc.", "Not in DB", "Phase 8"),
        ("custom_properties", "Dict", "R", "docProps/custom.xml: user-defined key/value pairs", "Not in DB", "Phase 8"),
        ("custom_xml_parts", "List[Dict]", "R", "Custom XML parts and their relationships (customXml/)", "Not in DB", "Phase 8"),
        ("tags", "List[Dict]", "R", "Tag parts attached to slide or shapes (ppt/tags/)", "Not in DB", "Phase 8"),
        ("ext_lst_raw", "str", "R", "Raw XML of <a:extLst> / unknown extension elements on slide", "Not in DB", "Phase 8"),
        ("compatibility_markup", "str", "R", "AlternateContent / mc:Choice / mc:Fallback markup", "Not in DB", "Phase 8"),
        # ── NEW: Per-part relationship graph ──
        ("all_part_uris", "List[str]", "R", "URI for every part in the package (full OPC manifest)", "Not in DB", "Phase 8"),
        ("all_part_content_types", "Dict", "R", "Content type for every part: {uri: content_type}", "Not in DB", "Phase 8"),
        ("all_relationships", "List[Dict]", "R", "All relationships: [{source_part, rel_type, rel_id, target, target_mode}]", "Not in DB", "Phase 8"),
        ("slide_relationships", "List[Dict]", "R", "This slide's relationships: [{rel_type, rel_id, target, target_mode}]", "Not in DB", "Phase 8"),
        ("presentation_order_vs_part_order", "Dict", "R", "Mapping of presentation slideIdLst order vs physical part numbering", "Not in DB", "Phase 8"),
        ("slide_id_to_rel_id_map", "Dict", "R", "Mapping of sldId numeric IDs to rId relationship IDs", "Not in DB", "Phase 8"),
        ("content_types_xml_deltas", "str", "R", "Package-wide [Content_Types].xml non-standard entries (overrides/defaults)", "Not in DB", "Phase 8"),
        ("unknown_parts", "List[Dict]", "R", "Unrecognized parts: [{uri, content_type, raw_bytes_sha256}] — pass-through", "Not in DB", "Phase 8"),
        ("per_part_raw_xml_fallback", "Dict", "R", "Per-part raw XML blob fallback keyed by part URI", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 2. SLIDE LAYOUT, PLACEHOLDER & INHERITANCE
    # ══════════════════════════════════════════════════════════════════════════
    ("2. SLIDE LAYOUT & INHERITANCE", [
        ("slide_master_ref", "str", "M", "Reference to slide master part — required for theme/color resolution", "Not in DB", "Phase 8"),
        ("slide_layout_ref", "str", "M", "Reference to slide layout part — required for placeholder inheritance", "Not in DB", "Phase 8"),
        ("slide_layout_name", "str", "A", "Human-readable layout name (e.g. 'Title Slide', 'Blank')", "Not in DB", "Phase 8"),
        ("slide_layout_type", "str", "A", "Layout type enum (title, obj, twoObj, blank, etc.)", "Not in DB", "Phase 8"),
        ("placeholder_type", "str", "M", "Placeholder type: title/body/ctrTitle/subTitle/dt/ftr/sldNum/etc. Empty if not a placeholder", "Not in DB", "Phase 8"),
        ("placeholder_idx", "int", "A", "Placeholder index (idx attribute) — maps to layout/master placeholder", "Not in DB", "Phase 8"),
        ("placeholder_orient", "str", "A", "Placeholder orientation: horz/vert", "Not in DB", "Phase 8"),
        ("placeholder_size", "str", "A", "Placeholder size hint: full/half/quarter", "Not in DB", "Phase 8"),
        ("placeholder_has_custom_prompt", "bool", "A", "Whether placeholder has custom prompt text (vs default)", "Not in DB", "Phase 8"),
        ("is_placeholder", "bool", "M", "Whether this shape is a placeholder (has <p:ph> element)", "Not in DB", "Phase 8"),
        ("inherits_geometry_from_layout", "bool", "A", "Whether position/size inherited from layout (not explicit on shape)", "Not in DB", "Phase 8"),
        ("inherits_text_style_from_layout", "bool", "A", "Whether text style inherited from layout (not explicit on shape)", "Not in DB", "Phase 8"),
        ("inherits_from_master", "bool", "A", "Whether properties are inherited from master (not explicit on shape or layout)", "Not in DB", "Phase 10"),
        ("master_text_style_ref", "str", "R", "Reference to master text style for this placeholder level", "Not in DB", "Phase 10"),
        ("clr_map_ovr", "Dict", "R", "Per-slide color map override (<p:clrMapOvr>) — overrides master color mapping", "Not in DB", "Phase 10"),
        ("show_header", "bool", "A", "Header visibility on this slide", "Not in DB", "Phase 8"),
        ("show_footer", "bool", "A", "Footer visibility on this slide", "Not in DB", "Phase 8"),
        ("show_date", "bool", "A", "Date/time visibility on this slide", "Not in DB", "Phase 8"),
        ("show_slide_number", "bool", "A", "Slide number visibility on this slide", "Not in DB", "Phase 8"),
        ("hidden_slide", "bool", "A", "Whether this slide is hidden in presentation", "Not in DB", "Phase 8"),
        # ── NEW: date/footer/sldNum placeholder state ──
        ("date_placeholder_state", "Dict", "R", "Date placeholder config: {isAutoDate, dateFormat, fixedText}", "Not in DB", "Phase 8"),
        ("footer_placeholder_text", "str", "R", "Footer placeholder fixed text", "Not in DB", "Phase 8"),
        ("slide_number_start", "int", "A", "First slide number (from presentation-level firstSlideNum)", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 3. SLIDE-LEVEL PROPERTIES
    # ══════════════════════════════════════════════════════════════════════════
    ("3. SLIDE-LEVEL PROPERTIES", [
        ("slide_width", "int", "A", "Slide width in EMU (default 12,192,000)", "Not in DB", "Phase 5"),
        ("slide_height", "int", "A", "Slide height in EMU (default 6,858,000)", "Not in DB", "Phase 5"),
        ("slide_aspect_ratio", "float", "A", "Width/height ratio (16:9 = 1.778)", "Not in DB", "Phase 5"),
        ("background_type", "str", "A", "solid/gradient/image/pattern/none", "Not in DB", "Phase 10"),
        ("background_colors", "List[str]", "A", "Background color hex codes", "Not in DB", "Phase 10"),
        ("background_image_path", "str", "A", "Reference to background image if present", "Not in DB", "Phase 10"),
        ("theme_name", "str", "A", "Theme name from PPTX package", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 4. INFOGRAPHIC STRUCTURE
    # ══════════════════════════════════════════════════════════════════════════
    ("4. INFOGRAPHIC STRUCTURE", [
        ("stage_count", "int", "M", "Number of repeating stages in source", "templates.stage_count", "Done"),
        ("min_stages", "int", "A/U", "Minimum stages that work visually (default 2)", "Not in DB", "Phase 6"),
        ("max_stages", "int", "A/U", "Maximum stages before overflow (default 12)", "Not in DB", "Phase 6"),
        ("progression_axis", "str", "M", "vertical/horizontal/radial/grid/freeform", "templates.axis", "Done"),
        ("progression_direction", "str", "A", "forward(L-R, T-B) / reverse(R-L, B-T)", "Not in DB", "Phase 5"),
        ("family_count", "int", "A", "Number of independent repeating families", "Computed", "Phase 4"),
        ("family_relationships", "List[Dict]", "A", "How families relate (independent/nested/anchored)", "Not in DB", "Phase 7"),
        ("is_opaque", "bool", "A", "Non-identity transforms present", "layout_descriptor_json", "Done"),
        ("transform_type", "str", "A", "identity/perspective_3d/scaled/rotated", "Not in DB", "Phase 5"),
        ("has_virtual_wrapper", "bool", "A", "Whether a synthetic parent was created", "layout_descriptor_json", "Done"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 5. GEOMETRY — ENVELOPE & BOUNDS
    # ══════════════════════════════════════════════════════════════════════════
    ("5. GEOMETRY - ENVELOPE & BOUNDS", [
        ("envelope_x", "int", "A", "Infographic bounding box left (EMU)", "Not in DB", "Phase 5"),
        ("envelope_y", "int", "A", "Infographic bounding box top (EMU)", "Not in DB", "Phase 5"),
        ("envelope_cx", "int", "A", "Infographic bounding box width (EMU)", "Not in DB", "Phase 5"),
        ("envelope_cy", "int", "A", "Infographic bounding box height (EMU)", "Not in DB", "Phase 5"),
        ("envelope_x_ratio", "float", "A", "envelope_x / slide_width", "Not in DB", "Phase 5"),
        ("envelope_y_ratio", "float", "A", "envelope_y / slide_height", "Not in DB", "Phase 5"),
        ("envelope_cx_ratio", "float", "A", "envelope_cx / slide_width", "Not in DB", "Phase 5"),
        ("envelope_cy_ratio", "float", "A", "envelope_cy / slide_height", "Not in DB", "Phase 5"),
        ("visual_center_x", "int", "M", "Visual center X of infographic (EMU)", "Not in DB", "Phase 5"),
        ("visual_center_y", "int", "M", "Visual center Y of infographic (EMU)", "Not in DB", "Phase 5"),
        ("visual_center_x_ratio", "float", "A", "visual_center_x / slide_width", "Not in DB", "Phase 5"),
        ("visual_center_y_ratio", "float", "A", "visual_center_y / slide_height", "Not in DB", "Phase 5"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 6. GEOMETRY — STAGE SIZING (Normalized)
    # ══════════════════════════════════════════════════════════════════════════
    ("6. GEOMETRY - STAGE SIZING (Normalized)", [
        ("width_ratios", "List[float]", "M", "Per-stage width as ratio of max width (0.0-1.0)", "Not in DB", "Phase 5"),
        ("height_ratios", "List[float]", "M", "Per-stage height as ratio of max height (0.0-1.0)", "Not in DB", "Phase 5"),
        ("taper_type", "str", "M", "none/linear/exponential/stepped/custom", "Not in DB", "Phase 5"),
        ("taper_direction", "str", "A", "ascending(small-large)/descending(large-small)", "Not in DB", "Phase 5"),
        ("taper_curve", "List[Tuple]", "A", "Normalized (t, ratio) control points for custom taper", "Not in DB", "Phase 5"),
        ("size_progression_fn", "str", "A", "constant/linear/geometric/two_class", "Not in DB", "Phase 5"),
        ("size_progression_params", "Dict", "A", "Parameters for the progression function", "Not in DB", "Phase 5"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 7. GEOMETRY — STAGE POSITIONING (Normalized)
    # ══════════════════════════════════════════════════════════════════════════
    ("7. GEOMETRY - STAGE POSITIONING (Normalized)", [
        ("centering_rule", "str", "M", "center_x/center_y/center_both/none/custom", "Not in DB", "Phase 5"),
        ("spacing_mode", "str", "M", "uniform/proportional/overlap/custom", "Not in DB", "Phase 5"),
        ("spacing_ratios", "List[float]", "A", "Gap between stages as ratio of envelope size", "Not in DB", "Phase 5"),
        ("overlap_ratio", "float", "A", "How much adjacent stages overlap (0.0-1.0)", "layout_descriptor_json", "Done"),
        ("position_ratios", "List[Dict]", "A", "Per-stage {x_ratio, y_ratio} relative to envelope", "Not in DB", "Phase 5"),
        ("z_order_rule", "str", "A", "back_to_front/front_to_back/xml_order/custom", "Not in DB", "Phase 5"),
        ("z_order_sequence", "List[int]", "R", "Explicit z-order indices if custom", "unit_xml_order", "Done"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 8. GEOMETRY — TRUE OOXML DEPTH
    # ══════════════════════════════════════════════════════════════════════════
    ("8. GEOMETRY - OOXML DEPTH", [
        ("xfrm_raw", "Dict", "R", "Complete raw <a:xfrm> element: off, ext, chOff, chExt, rot, flipH, flipV", "Not in DB", "Phase 8"),
        ("skew_x", "float", "A", "X skew/shear angle (from transforms/extensions)", "Not in DB", "Phase 8"),
        ("skew_y", "float", "A", "Y skew/shear angle (from transforms/extensions)", "Not in DB", "Phase 8"),
        ("scene3d", "Dict", "R", "Raw <a:scene3d> element: camera, lightRig presets", "Not in DB", "Phase 10"),
        ("sp3d", "Dict", "R", "Raw <a:sp3d> element: extrusion, bevel, contour, material", "Not in DB", "Phase 10"),
        ("bevel_top", "Dict", "A", "Top bevel {type, width, height} from sp3d", "Not in DB", "Phase 10"),
        ("bevel_bottom", "Dict", "A", "Bottom bevel {type, width, height} from sp3d", "Not in DB", "Phase 10"),
        ("extrusion_depth", "int", "A", "3D extrusion depth in EMU", "Not in DB", "Phase 10"),
        ("camera_preset", "str", "A", "3D camera preset name (orthographicFront, perspectiveFront, etc.)", "Not in DB", "Phase 10"),
        ("light_rig", "Dict", "A", "Light rig {type, direction} from scene3d", "Not in DB", "Phase 10"),
        ("connection_sites", "List[Dict]", "R", "Custom connection site definitions on shape", "Not in DB", "Phase 8"),
        ("guide_list", "List[Dict]", "R", "Shape guide definitions for custom geometry", "Not in DB", "Phase 8"),
        ("adjust_value_list_raw", "str", "R", "Raw <a:avLst> XML with all adjustment values", "Not in DB", "Phase 8"),
        ("preset_geometry_raw", "str", "R", "Raw <a:prstGeom> XML including prst attribute and avLst", "Not in DB", "Phase 8"),
        ("custom_geometry_raw", "str", "R", "Raw <a:custGeom> XML: pathLst, avLst, gdLst, ahLst, cxnLst, rect", "Not in DB", "Phase 8"),
        ("path_fill_rule", "str", "A", "Fill rule for custom geometry paths: norm/none/lighten/darken/etc.", "Not in DB", "Phase 8"),
        ("path_close_state", "List[bool]", "R", "Whether each path in custGeom is closed", "Not in DB", "Phase 8"),
        ("path_segment_types", "List[str]", "R", "Segment types per path: moveTo/lnTo/arcTo/cubicBezTo/quadBezTo/close", "Not in DB", "Phase 8"),
        ("text_box_rotation", "float", "A", "Text body rotation separate from shape rotation (bodyPr rot)", "Not in DB", "Phase 8"),
        # ── NEW: Deeper geometry minutiae ──
        ("guide_formulas", "List[str]", "R", "Guide formula expressions from <a:gdLst> (e.g. '*/w 100 1')", "Not in DB", "Phase 8"),
        ("connector_adjust_handles", "List[Dict]", "R", "Connector-specific adjustment handle positions", "Not in DB", "Phase 8"),
        ("freeform_path_commands_raw", "str", "R", "Exact freeform path command list as raw XML", "Not in DB", "Phase 8"),
        ("shape_rotation_degrees", "float", "A", "Shape-level rotation in degrees (from xfrm rot)", "shape_elements.rotation", "Done"),
        ("text_body_rotation_degrees", "float", "A", "Text body rotation in degrees (from bodyPr rot) — separate from shape", "Not in DB", "Phase 8"),
        ("group_rotation_degrees", "float", "A", "Group-level rotation in degrees (from grpSpPr xfrm rot)", "Not in DB", "Phase 8"),
        ("text_box_internal_margins_raw", "Dict", "R", "Text box bodyPr margins as raw {lIns, tIns, rIns, bIns}", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 9. GEOMETRY — RAW COORDINATES (Preserved)
    # ══════════════════════════════════════════════════════════════════════════
    ("9. GEOMETRY - RAW COORDINATES (Preserved)", [
        ("raw_stage_positions", "List[Dict]", "R", "Original {x, y, cx, cy} per stage in EMU", "layout_descriptor_json.units", "Done"),
        ("raw_stage_transforms", "List[Dict]", "R", "Original {chOff_x, chOff_y, chExt_cx, chExt_cy} per stage", "layout_descriptor_json", "Done"),
        ("raw_parent_transform", "Dict", "R", "Parent group {off, ext, chOff, chExt}", "layout_descriptor_json", "Done"),
        ("raw_unit_xml_order", "List[int]", "R", "Spatial to XML index mapping", "unit_xml_order", "Done"),
        ("raw_parent_group_xml", "str", "R", "Complete parent group XML blob", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 10. NON-VISUAL SHAPE METADATA
    # ══════════════════════════════════════════════════════════════════════════
    ("10. NON-VISUAL SHAPE METADATA", [
        ("shape_id", "int", "M", "Unique shape ID within slide (cNvPr id) — required for connectors, animations, hyperlinks", "Not in DB", "Phase 8"),
        ("shape_name", "str", "M", "Shape name (cNvPr name) — required for identity mapping across regenerations", "shape_elements.annotation_name", "Partial"),
        ("creation_id", "str", "R", "Shape creation ID (a16:creationId) for cross-version tracking", "Not in DB", "Phase 8"),
        ("cNvPr_raw", "str", "R", "Raw XML of <p:cNvPr> element for roundtrip", "Not in DB", "Phase 8"),
        ("non_visual_props_raw", "str", "R", "Raw XML of <p:nvSpPr> / <p:nvGrpSpPr> / <p:nvPicPr> etc.", "Not in DB", "Phase 8"),
        ("alt_text_title", "str", "A", "Accessibility title (cNvPr title attribute)", "Not in DB", "Phase 8"),
        ("alt_text_description", "str", "A", "Accessibility description (cNvPr descr attribute)", "Not in DB", "Phase 8"),
        ("decorative", "bool", "A", "Marked as decorative for accessibility (adec:decorative)", "Not in DB", "Phase 8"),
        ("is_hidden", "bool", "A", "Shape is hidden (cNvPr hidden=1)", "Not in DB", "Phase 8"),
        ("is_locked", "bool", "A", "Shape is locked (cNvSpPr fLocksText, etc.)", "Not in DB", "Phase 8"),
        ("print_object", "bool", "A", "Whether shape prints (default true)", "Not in DB", "Phase 8"),
        ("selection_lock", "bool", "A", "Shape cannot be selected (noSelect)", "Not in DB", "Phase 8"),
        ("resize_lock", "bool", "A", "Shape cannot be resized (noResize)", "Not in DB", "Phase 8"),
        ("move_lock", "bool", "A", "Shape cannot be moved (noMove)", "Not in DB", "Phase 8"),
        ("rotation_lock", "bool", "A", "Shape cannot be rotated (noRot)", "Not in DB", "Phase 8"),
        ("text_lock", "bool", "A", "Shape text cannot be edited (noEditText)", "Not in DB", "Phase 8"),
        ("grouping_lock", "bool", "A", "Shape cannot be grouped/ungrouped (noGrp)", "Not in DB", "Phase 8"),
        # ── NEW: Additional non-visual metadata ──
        ("is_comment_anchor", "bool", "A", "Whether shape is a comment anchor (linked to comment)", "Not in DB", "Phase 8"),
        ("is_user_drawn", "bool", "A", "Whether shape was user-drawn vs layout/master inherited", "Not in DB", "Phase 8"),
        ("macro", "str", "R", "VBA macro name assigned to shape click event", "Not in DB", "Phase 8"),
        ("fPublished", "bool", "A", "Whether shape is published (fPublished attribute)", "Not in DB", "Phase 8"),
        ("bookmark_id", "str", "R", "Bookmark ID linked to this shape", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 11. ELEMENT CLASSIFICATION
    # ══════════════════════════════════════════════════════════════════════════
    ("11. ELEMENT CLASSIFICATION", [
        ("element_role", "str", "M", "stage_unit/stage_internal/stage_companion/external_companion/fixed/structural_decoration", "shape_elements.element_role", "Done"),
        ("element_category", "str", "A", "structural/visual/contextual/decorative/content", "shape_elements.category", "Done"),
        ("zone_type", "str", "A", "label/value/description/shape/icon/connector/title/subtitle", "shape_elements.zone_type", "Done"),
        ("content_hint", "str", "A", "title/subtitle/heading/body/label/date/number/description", "Not in DB", "Phase 8"),
        ("is_repeatable", "bool", "A", "Whether element repeats across stages", "Derived from role", "Done"),
        ("stage_index", "int", "A", "Which stage this element belongs to (1-based)", "shape_elements.stage_index", "Done"),
        ("family_index", "int", "A", "Which family this element belongs to (0-based)", "shape_elements.family_index", "Phase 4"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 12. COMPANION POSITIONING (Normalized)
    # ══════════════════════════════════════════════════════════════════════════
    ("12. COMPANION POSITIONING (Normalized)", [
        ("companion_anchor_type", "str", "A", "stage_relative/fixed/floating", "Not in DB", "Phase 7"),
        ("companion_p_ratio", "float", "A", "Position along stage's primary axis (0.0-1.0)", "path_data_json.p_ratio", "Done"),
        ("companion_c_offset_ratio", "float", "A", "Cross-axis offset as ratio of stage size", "Not in DB", "Phase 7"),
        ("companion_side", "str", "A", "left/right/above/below/alternating", "Not in DB", "Phase 7"),
        ("companion_alternating_pattern", "str", "A", "LR/RL/LRRL/none", "Not in DB", "Phase 7"),
        ("companion_scale_with_stage", "bool", "A", "Whether companion resizes with stage", "Not in DB", "Phase 7"),
        ("companion_constraints", "List[Dict]", "A", "Constraint rules: right_of_edge, centered_on, spans_stages", "Not in DB", "Phase 7"),
        ("companion_width_ratio_to_stage", "float", "A", "Companion width / stage width", "Not in DB", "Phase 7"),
        ("companion_height_ratio_to_stage", "float", "A", "Companion height / stage height", "Not in DB", "Phase 7"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 13. SHAPE PROPERTIES
    # ══════════════════════════════════════════════════════════════════════════
    ("13. SHAPE PROPERTIES", [
        ("shape_type", "str", "M", "auto_shape/freeform/text_box/group/picture/chart/table/smartart/ole/connector — needed for dispatch", "shape_elements.shape_type", "Done"),
        ("auto_shape_preset", "str", "A", "prstGeom type: rect/roundRect/ellipse/triangle/diamond/chevron/donut/arc/...", "Not in DB", "Phase 8"),
        ("shape_geometry_type", "str", "A", "preset/custom/freeform", "Not in DB", "Phase 8"),
        ("custom_geometry_path", "str", "R", "SVG-style path data for freeform shapes", "Not in DB", "Phase 8"),
        ("has_3d_effect", "bool", "A", "Whether 3D rotation/extrusion applied", "Not in DB", "Phase 8"),
        ("rotation_degrees", "float", "A", "Shape rotation in degrees", "shape_elements.rotation", "Done"),
        ("flip_h", "bool", "A", "Horizontal flip", "shape_elements.flip_h", "Done"),
        ("flip_v", "bool", "A", "Vertical flip", "shape_elements.flip_v", "Done"),
        ("adjustment_handles", "List[Dict]", "A", "prstGeom adj guide values {name, value}", "Not in DB", "Phase 8"),
        ("line_dash_style", "str", "A", "solid/dash/dot/dashDot/custom", "Not in DB", "Phase 10"),
        ("line_end_type", "str", "A", "none/arrow/diamond/oval/stealth", "Not in DB", "Phase 10"),
        ("line_join_type", "str", "A", "round/bevel/miter", "Not in DB", "Phase 10"),
        ("corner_radius", "int", "A", "Rounded corner radius in EMU", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 14. FILL & STROKE (Deep)
    # ══════════════════════════════════════════════════════════════════════════
    ("14. FILL & STROKE", [
        ("fill_type", "str", "A", "solid/gradient/pattern/picture/none", "shape_elements.fill_type", "Done"),
        ("fill_colors", "List[str]", "A", "Fill color hex codes", "shape_elements.fill_color", "Done"),
        ("fill_color_scheme_refs", "List[str]", "A", "Theme color references (accent1, dk1, etc.)", "Not in DB", "Phase 10"),
        ("fill_angle", "float", "A", "Gradient angle in degrees", "Not in DB", "Phase 10"),
        ("fill_gradient_stops", "List[Dict]", "A", "{position, color, alpha} gradient stops", "Not in DB", "Phase 10"),
        ("fill_pattern_type", "str", "A", "pattFill preset (dkDnDiag, ltGrid, etc.)", "Not in DB", "Phase 10"),
        ("fill_picture_ref", "str", "A", "Reference to embedded image for picture fill", "Not in DB", "Phase 10"),
        ("fill_transparency", "float", "A", "Fill transparency 0.0-1.0", "Not in DB", "Phase 10"),
        ("stroke_color", "str", "A", "Border color hex", "shape_elements.stroke_color", "Done"),
        ("stroke_color_scheme_ref", "str", "A", "Theme color reference for stroke", "Not in DB", "Phase 10"),
        ("stroke_width", "float", "A", "Border width in EMU", "shape_elements.stroke_width", "Done"),
        ("stroke_transparency", "float", "A", "Stroke transparency 0.0-1.0", "Not in DB", "Phase 10"),
        ("opacity", "float", "A", "Overall shape opacity 0.0-1.0", "Not in DB", "Phase 10"),
        # ── NEW: Color/fill/stroke minutiae ──
        ("scheme_color_transform_stack", "List[Dict]", "R", "Ordered color transforms: [{op: tint/shade/lumMod/lumOff/satMod/alpha/..., val}]", "Not in DB", "Phase 10"),
        ("solidFill_raw", "str", "R", "Raw <a:solidFill> XML for exact roundtrip", "Not in DB", "Phase 10"),
        ("gradFill_raw", "str", "R", "Raw <a:gradFill> XML for exact roundtrip", "Not in DB", "Phase 10"),
        ("pattFill_fg_color", "str", "A", "Pattern fill foreground color hex", "Not in DB", "Phase 10"),
        ("pattFill_bg_color", "str", "A", "Pattern fill background color hex", "Not in DB", "Phase 10"),
        ("gradient_path_type", "str", "A", "Gradient path type: linear/circle/rect/shape", "Not in DB", "Phase 10"),
        ("gradient_path_fill_to_rect", "Dict", "A", "Gradient path fillToRect {l, t, r, b} percentages", "Not in DB", "Phase 10"),
        ("picture_fill_tile_mode", "bool", "A", "True=tile, False=stretch for picture fills", "Not in DB", "Phase 10"),
        ("picture_fill_flip_mode", "str", "A", "Tile flip mode: none/x/y/xy", "Not in DB", "Phase 10"),
        ("fill_rotate_with_shape", "bool", "A", "Whether fill rotates with shape (rotWithShape)", "Not in DB", "Phase 10"),
        ("compound_line_type", "str", "A", "Line compound type: sng/dbl/thickThin/thinThick/tri", "Not in DB", "Phase 10"),
        ("line_cap_style", "str", "A", "Line cap: flat/round/square", "Not in DB", "Phase 10"),
        ("line_alignment", "str", "A", "Line alignment: center/inset", "Not in DB", "Phase 10"),
        ("line_begin_arrow_type", "str", "A", "Begin arrow type: none/triangle/stealth/diamond/oval/arrow", "Not in DB", "Phase 10"),
        ("line_begin_arrow_width", "str", "A", "Begin arrow width: sm/med/lg", "Not in DB", "Phase 10"),
        ("line_begin_arrow_length", "str", "A", "Begin arrow length: sm/med/lg", "Not in DB", "Phase 10"),
        ("line_end_arrow_type", "str", "A", "End arrow type: none/triangle/stealth/diamond/oval/arrow", "Not in DB", "Phase 10"),
        ("line_end_arrow_width", "str", "A", "End arrow width: sm/med/lg", "Not in DB", "Phase 10"),
        ("line_end_arrow_length", "str", "A", "End arrow length: sm/med/lg", "Not in DB", "Phase 10"),
        ("miter_limit", "int", "A", "Miter join limit in percentage (lim attribute)", "Not in DB", "Phase 10"),
        ("preset_dash_custom_params", "List[Dict]", "R", "Custom dash pattern: [{d, sp}] for custDash", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 15. SHADOW & EFFECTS (Deep)
    # ══════════════════════════════════════════════════════════════════════════
    ("15. SHADOW & EFFECTS", [
        ("has_shadow", "bool", "A", "Whether shadow effect applied", "Not in DB", "Phase 10"),
        ("shadow_type", "str", "A", "outer/inner/none", "Not in DB", "Phase 10"),
        ("shadow_color", "str", "A", "Shadow color hex", "Not in DB", "Phase 10"),
        ("shadow_blur_radius", "int", "A", "Shadow blur in EMU", "Not in DB", "Phase 10"),
        ("shadow_offset_x", "int", "A", "Shadow X offset in EMU", "Not in DB", "Phase 10"),
        ("shadow_offset_y", "int", "A", "Shadow Y offset in EMU", "Not in DB", "Phase 10"),
        ("shadow_transparency", "float", "A", "Shadow transparency 0.0-1.0", "Not in DB", "Phase 10"),
        ("has_reflection", "bool", "A", "Whether reflection effect applied", "Not in DB", "Phase 10"),
        ("has_glow", "bool", "A", "Whether glow effect applied", "Not in DB", "Phase 10"),
        ("glow_color", "str", "A", "Glow color hex", "Not in DB", "Phase 10"),
        ("glow_radius", "int", "A", "Glow radius in EMU", "Not in DB", "Phase 10"),
        ("has_soft_edges", "bool", "A", "Whether soft edge effect applied", "Not in DB", "Phase 10"),
        ("soft_edge_radius", "int", "A", "Soft edge radius in EMU", "Not in DB", "Phase 10"),
        ("has_3d_format", "bool", "A", "Whether 3D bevel/material applied", "Not in DB", "Phase 10"),
        ("bevel_type", "str", "A", "Top/bottom bevel preset", "Not in DB", "Phase 10"),
        ("material_type", "str", "A", "matte/warmMatte/plastic/metal/etc.", "Not in DB", "Phase 10"),
        ("lighting_type", "str", "A", "threePt/balance/harsh/soft/flat/etc.", "Not in DB", "Phase 10"),
        # ── NEW: Effect stack minutiae ──
        ("effectLst_raw", "str", "R", "Raw <a:effectLst> XML for exact roundtrip", "Not in DB", "Phase 10"),
        ("effectDag_raw", "str", "R", "Raw <a:effectDag> XML if present (effect DAG)", "Not in DB", "Phase 10"),
        ("reflection_distance", "int", "A", "Reflection distance in EMU", "Not in DB", "Phase 10"),
        ("reflection_size_pct", "int", "A", "Reflection size as percentage", "Not in DB", "Phase 10"),
        ("reflection_start_opacity", "float", "A", "Reflection start opacity 0.0-1.0", "Not in DB", "Phase 10"),
        ("reflection_end_opacity", "float", "A", "Reflection end opacity 0.0-1.0", "Not in DB", "Phase 10"),
        ("glow_alpha", "float", "A", "Glow alpha/transparency 0.0-1.0", "Not in DB", "Phase 10"),
        ("fill_overlay", "Dict", "R", "Fill overlay effect {blend_mode, fill_props}", "Not in DB", "Phase 10"),
        ("duotone", "Dict", "R", "Duotone color effect {color1, color2}", "Not in DB", "Phase 10"),
        ("tint_recolor_transforms", "List[Dict]", "R", "Tint/recolor transform stack", "Not in DB", "Phase 10"),
        ("artistic_effect", "Dict", "R", "Artistic effect payload: {type, params} if present", "Not in DB", "Phase 10"),
        ("exact_3d_scene_raw", "str", "R", "Exact 3D scene/camera/light/material/extrusion/bevel raw XML", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 16. TEXT PROPERTIES (Full Model)
    # ══════════════════════════════════════════════════════════════════════════
    ("16. TEXT PROPERTIES", [
        ("has_text", "bool", "A", "Whether element contains text", "shape_elements.has_text", "Done"),
        ("placeholder_text", "str", "A", "Default/placeholder text content", "shape_elements.text_content", "Done"),
        ("text_runs", "List[Dict]", "A", "JSON: [{text, font_name, font_size, font_color, bold, italic, underline}]", "shape_elements.text_runs", "Done"),
        ("paragraph_count", "int", "A", "Number of paragraphs", "shape_elements.paragraph_count", "Done"),
        ("text_anchor", "str", "A", "Horizontal alignment: left/center/right/justify", "shape_elements.text_alignment", "Done"),
        ("text_valign", "str", "A", "Vertical alignment: top/middle/bottom", "shape_elements.text_valign", "Done"),
        ("text_wrap", "str", "A", "wrap/none/square", "shape_elements.text_wrap", "Done"),
        ("auto_fit", "str", "A", "normal/shrink/none", "shape_elements.auto_fit", "Done"),
        ("max_chars", "int", "A", "Estimated max characters from box + font", "Not in DB", "Phase 8"),
        # ── Per-paragraph properties ──
        ("paragraphs", "List[Dict]", "A", "Per-paragraph: {alignment, indent, hanging_indent, level, spacing, runs[]}", "Not in DB", "Phase 10"),
        ("paragraph_alignment", "List[str]", "A", "Per-paragraph alignment: l/ctr/r/just/justLow/dist/thaiDist", "Not in DB", "Phase 10"),
        ("paragraph_indent", "List[int]", "A", "Per-paragraph first-line indent in EMU", "Not in DB", "Phase 10"),
        ("paragraph_hanging_indent", "List[int]", "A", "Per-paragraph hanging indent (marL) in EMU", "Not in DB", "Phase 10"),
        ("default_run_props", "Dict", "R", "Default run properties from <a:defRPr> on text body", "Not in DB", "Phase 10"),
        ("end_para_run_props", "List[Dict]", "R", "End-of-paragraph run properties <a:endParaRPr> per paragraph", "Not in DB", "Phase 10"),
        ("text_direction", "str", "A", "horizontal/vertical/stacked/eaVert/mongolianVert/wordArtVert", "Not in DB", "Phase 10"),
        ("text_columns", "int", "A", "Number of text columns in text box (bodyPr numCol)", "Not in DB", "Phase 10"),
        ("text_column_spacing", "int", "A", "Spacing between text columns in EMU", "Not in DB", "Phase 10"),
        ("text_warp_preset", "str", "A", "WordArt/text warp preset name (e.g. textArchUp, textWave1)", "Not in DB", "Phase 10"),
        ("text_warp_adjust", "List[Dict]", "A", "Warp adjustment values for WordArt transforms", "Not in DB", "Phase 10"),
        ("vertical_text_type", "str", "A", "Vertical text variant: vert/vert270/wordArtVert/eaVert/mongolianVert", "Not in DB", "Phase 10"),
        # ── NEW: Body/box-level minutiae ──
        ("bodyPr_raw", "str", "R", "Raw <a:bodyPr> XML for exact roundtrip", "Not in DB", "Phase 10"),
        ("anchor_ctr", "bool", "A", "Whether text is centered within anchor (anchorCtr attribute)", "Not in DB", "Phase 10"),
        ("upright", "bool", "A", "Text upright (not rotated with shape) flag", "Not in DB", "Phase 10"),
        ("vert_overflow", "str", "A", "Vertical overflow: overflow/ellipsis/clip", "Not in DB", "Phase 10"),
        ("horz_overflow", "str", "A", "Horizontal overflow: overflow/clip", "Not in DB", "Phase 10"),
        ("rtl_col", "bool", "A", "Right-to-left columns flag", "Not in DB", "Phase 10"),
        ("from_word_art", "bool", "A", "Whether text body originated from WordArt (fromWordArt)", "Not in DB", "Phase 10"),
        ("scene3d_text", "Dict", "R", "3D scene applied to text body (separate from shape 3D)", "Not in DB", "Phase 10"),
        ("text_fit_raw", "str", "R", "Raw text fit XML: <a:noAutofit>, <a:normAutofit>, <a:spAutoFit>", "Not in DB", "Phase 10"),
        # ── NEW: Per-paragraph minutiae ──
        ("paragraph_marL", "List[int]", "R", "Per-paragraph left margin (marL) in EMU", "Not in DB", "Phase 10"),
        ("paragraph_marR", "List[int]", "R", "Per-paragraph right margin (marR) in EMU", "Not in DB", "Phase 10"),
        ("paragraph_tab_stops", "List[List[Dict]]", "R", "Per-paragraph exact tab stop definitions [{pos, algn}]", "Not in DB", "Phase 10"),
        ("paragraph_defRPr", "List[Dict]", "R", "Per-paragraph default run properties <a:defRPr>", "Not in DB", "Phase 10"),
        ("bullet_font_follow_text", "bool", "A", "Bullet font follows text font flag", "Not in DB", "Phase 10"),
        ("bullet_color_follow_text", "bool", "A", "Bullet color follows text color flag", "Not in DB", "Phase 10"),
        ("bullet_size_follow_text", "bool", "A", "Bullet size follows text size flag", "Not in DB", "Phase 10"),
        ("ea_line_break_flags", "Dict", "R", "East Asian line-breaking / kinsoku flags", "Not in DB", "Phase 10"),
        ("paragraph_rtl", "List[bool]", "R", "Per-paragraph RTL / bidi flag", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 17. FONT & RUN PROPERTIES (Full Model)
    # ══════════════════════════════════════════════════════════════════════════
    ("17. FONT & RUN PROPERTIES", [
        ("font_name", "str", "A", "Font family name", "shape_elements.font_name", "Done"),
        ("font_size", "int", "A", "Font size in hundredths of a point", "shape_elements.font_size", "Done"),
        ("font_color", "str", "A", "Text color hex", "shape_elements.font_color", "Done"),
        ("font_color_scheme_ref", "str", "A", "Theme color reference for text (e.g. dk1, lt1, accent1)", "Not in DB", "Phase 10"),
        ("font_bold", "bool", "A", "Bold flag", "shape_elements.font_bold", "Done"),
        ("font_italic", "bool", "A", "Italic flag", "shape_elements.font_italic", "Done"),
        ("font_underline", "str", "A", "none/single/double/heavy/dotted/dashed/dotDash/dotDotDash/wavy", "Not in DB", "Phase 10"),
        ("font_strikethrough", "str", "A", "none/single/double", "Not in DB", "Phase 10"),
        ("font_spacing", "int", "A", "Character spacing in hundredths of a point", "Not in DB", "Phase 10"),
        ("font_kerning", "int", "A", "Minimum font size for kerning", "Not in DB", "Phase 10"),
        ("font_baseline", "int", "A", "Baseline shift % (superscript +, subscript -)", "Not in DB", "Phase 10"),
        ("font_caps", "str", "A", "none/small/all", "Not in DB", "Phase 10"),
        ("font_theme_ref", "str", "A", "Theme font reference: +mj-lt (major latin), +mn-lt (minor latin), etc.", "Not in DB", "Phase 10"),
        ("font_fallbacks", "List[str]", "A", "Font fallback list: ea (East Asian), cs (Complex Script), sym (Symbol)", "Not in DB", "Phase 10"),
        ("run_language", "str", "A", "Language tag per run (e.g. en-US, zh-CN)", "Not in DB", "Phase 10"),
        ("run_alt_language", "str", "A", "Alternate language tag per run (altLang)", "Not in DB", "Phase 10"),
        ("run_rtl", "bool", "A", "Right-to-left flag per run", "Not in DB", "Phase 10"),
        ("text_highlight", "str", "A", "Text highlight color hex", "Not in DB", "Phase 10"),
        ("text_outline", "Dict", "A", "Text outline properties {color, width}", "Not in DB", "Phase 10"),
        ("run_hyperlink_id", "str", "R", "Hyperlink relationship ID attached to this run", "Not in DB", "Phase 8"),
        ("field_type", "str", "A", "Field type for auto-fields: slidenum/datetime/datetime1-13/etc.", "Not in DB", "Phase 8"),
        ("line_spacing", "float", "A", "Line spacing in points", "shape_elements.line_spacing", "Done"),
        ("space_before", "float", "A", "Paragraph space before in points", "shape_elements.space_before", "Done"),
        ("space_after", "float", "A", "Paragraph space after in points", "shape_elements.space_after", "Done"),
        ("text_inset", "Dict", "A", "{left, top, right, bottom} margin in EMU", "shape_elements.text_inset", "Done"),
        ("bullet_type", "str", "A", "none/char/autonum/picture", "shape_elements.bullet_type", "Done"),
        ("bullet_char", "str", "A", "Bullet character if char type", "shape_elements.bullet_char", "Done"),
        ("bullet_color", "str", "A", "Bullet color hex", "Not in DB", "Phase 10"),
        ("bullet_size_pct", "int", "A", "Bullet size as % of text size", "Not in DB", "Phase 10"),
        ("bullet_font", "str", "A", "Bullet font family (can differ from text font)", "Not in DB", "Phase 10"),
        ("bullet_scheme_ref", "str", "A", "Bullet color theme reference", "Not in DB", "Phase 10"),
        ("bullet_autonum_type", "str", "A", "Auto-number type: arabicPeriod/romanUcPeriod/alphaLcParenR/etc.", "Not in DB", "Phase 10"),
        ("bullet_autonum_start", "int", "A", "Auto-number start value (startAt attribute)", "Not in DB", "Phase 10"),
        ("indent_level", "int", "A", "Paragraph indent level (0-8)", "shape_elements.indent_level", "Done"),
        ("tab_stops", "List[int]", "A", "Tab stop positions in EMU", "Not in DB", "Phase 10"),
        # ── NEW: Run-level minutiae ──
        ("run_normalizeH", "bool", "A", "Normalize height flag per run", "Not in DB", "Phase 10"),
        ("run_kumimoji", "bool", "A", "Kumimoji (Japanese combining) flag per run", "Not in DB", "Phase 10"),
        ("run_uFill", "Dict", "R", "Underline fill properties", "Not in DB", "Phase 10"),
        ("run_uLn", "Dict", "R", "Underline line properties", "Not in DB", "Phase 10"),
        ("run_cap", "str", "A", "Capitalization per run: none/small/all", "Not in DB", "Phase 10"),
        ("run_kern", "int", "A", "Kerning per run in hundredths of a point", "Not in DB", "Phase 10"),
        ("run_spc", "int", "A", "Character spacing per run in hundredths of a point", "Not in DB", "Phase 10"),
        ("run_baseline", "int", "A", "Baseline per run (positive=super, negative=sub)", "Not in DB", "Phase 10"),
        ("run_proof", "bool", "A", "Proofing/spellcheck skip flag per run", "Not in DB", "Phase 10"),
        ("run_mouse_click_hyperlink", "str", "R", "Mouse-click hyperlink rel ID per run", "Not in DB", "Phase 8"),
        ("run_mouse_over_hyperlink", "str", "R", "Mouse-over (hover) hyperlink rel ID per run", "Not in DB", "Phase 8"),
        ("field_characters", "str", "R", "Field character codes for dynamic date-time fields", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 18. IMAGE & MEDIA (Complete)
    # ══════════════════════════════════════════════════════════════════════════
    ("18. IMAGE & MEDIA PROPERTIES", [
        ("image_content_type", "str", "A", "image/png, image/jpeg, image/svg+xml, etc.", "Not in DB", "Phase 8"),
        ("image_embed_ref", "str", "R", "Relationship ID to embedded image", "Not in DB", "Phase 8"),
        ("blip_rel_id", "str", "R", "blip r:embed or r:link relationship ID in shape XML", "Not in DB", "Phase 8"),
        ("binary_asset_sha256", "str", "R", "SHA-256 hash of binary asset for dedup and integrity", "Not in DB", "Phase 8"),
        ("image_is_embedded", "bool", "A", "True if embedded, False if linked externally", "Not in DB", "Phase 8"),
        ("image_source_uri", "str", "R", "Original source URI for linked images", "Not in DB", "Phase 8"),
        ("image_dpi", "int", "A", "Image resolution in DPI", "Not in DB", "Phase 8"),
        ("image_compression_state", "str", "A", "none/email/screen/print/hqprint (cstate attribute)", "Not in DB", "Phase 8"),
        ("image_original_size", "Dict", "A", "{width, height} in pixels", "Not in DB", "Phase 8"),
        ("image_crop", "Dict", "A", "{left, top, right, bottom} crop percentages", "Not in DB", "Phase 8"),
        ("picture_fill_transform", "Dict", "R", "Raw blipFill stretch/tile/srcRect transform", "Not in DB", "Phase 10"),
        ("image_recolor", "str", "A", "Color effect: none/grayscale/sepia/washout/etc.", "Not in DB", "Phase 10"),
        ("image_brightness", "float", "A", "Brightness adjustment -1.0 to 1.0", "Not in DB", "Phase 10"),
        ("image_contrast", "float", "A", "Contrast adjustment -1.0 to 1.0", "Not in DB", "Phase 10"),
        # ── NEW: Deeper picture minutiae ──
        ("image_part_uri", "str", "R", "Full part URI within package (e.g. ppt/media/image1.png)", "Not in DB", "Phase 8"),
        ("image_original_filename", "str", "R", "Original filename if preserved in metadata", "Not in DB", "Phase 8"),
        ("image_linked_file_path", "str", "R", "External file path for linked (not embedded) images", "Not in DB", "Phase 8"),
        ("image_src_rect", "Dict", "R", "Exact crop rect from <a:srcRect>: {l, t, r, b} in thousandths", "Not in DB", "Phase 8"),
        ("image_recolor_transform_stack", "List[Dict]", "R", "Full recolor transform stack (duotone, tint, etc.)", "Not in DB", "Phase 10"),
        ("image_transparency_stack", "List[Dict]", "R", "Transparency transforms on image", "Not in DB", "Phase 10"),
        ("image_soft_edges", "Dict", "A", "Soft edges applied to image {radius}", "Not in DB", "Phase 10"),
        ("image_shadow", "Dict", "A", "Shadow effect on image {type, color, blur, offset}", "Not in DB", "Phase 10"),
        ("image_reflection", "Dict", "A", "Reflection effect on image {distance, size, start_opacity, end_opacity}", "Not in DB", "Phase 10"),
        ("image_format_type", "str", "A", "svg/raster/wmf/emf — image vector/raster classification", "Not in DB", "Phase 8"),
        ("image_fallback_preview", "str", "R", "Fallback preview image rel ID (for SVG, etc.)", "Not in DB", "Phase 8"),
        ("image_dpi_metadata", "Dict", "R", "DPI and compression metadata if preserved in part", "Not in DB", "Phase 8"),
        # ── Audio/Video ──
        ("media_type", "str", "A", "none/audio/video — detected from relationship and content type", "Not in DB", "Phase 8"),
        ("poster_frame_ref", "str", "R", "Poster frame image relationship ID for video", "Not in DB", "Phase 8"),
        ("audio_video_rel_id", "str", "R", "Relationship ID pointing to media part", "Not in DB", "Phase 8"),
        ("playback_trim_start", "int", "A", "Media trim start in ms", "Not in DB", "Phase 8"),
        ("playback_trim_end", "int", "A", "Media trim end in ms", "Not in DB", "Phase 8"),
        ("playback_loop", "bool", "A", "Whether media loops", "Not in DB", "Phase 8"),
        ("playback_rewind", "bool", "A", "Whether media rewinds after playing", "Not in DB", "Phase 8"),
        ("playback_mute", "bool", "A", "Whether media is muted", "Not in DB", "Phase 8"),
        ("playback_volume", "float", "A", "Media volume 0.0-1.0", "Not in DB", "Phase 8"),
        ("playback_mode", "str", "A", "auto/onClick/onHover", "Not in DB", "Phase 8"),
        ("media_trigger_shape_id", "int", "R", "Shape ID that triggers media playback", "Not in DB", "Phase 8"),
        # ── NEW: Media minutiae ──
        ("media_bookmarks", "List[Dict]", "R", "Media cue points/bookmarks [{name, time_ms}]", "Not in DB", "Phase 8"),
        ("media_full_screen", "bool", "A", "Play video in full-screen mode", "Not in DB", "Phase 8"),
        ("media_play_across_slides", "bool", "A", "Continue playback across slide transitions", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 19. HYPERLINKS & ACTIONS (Relationship-Aware)
    # ══════════════════════════════════════════════════════════════════════════
    ("19. HYPERLINKS & ACTIONS", [
        ("has_hyperlink", "bool", "A", "Whether element has hyperlink", "Not in DB", "Phase 8"),
        ("hyperlink_rel_id", "str", "R", "Relationship ID for external hyperlink (r:id on hlinkClick)", "Not in DB", "Phase 8"),
        ("hyperlink_target", "str", "A", "Resolved hyperlink target URL", "Not in DB", "Phase 8"),
        ("hyperlink_anchor", "str", "A", "Bookmark/anchor within target (e.g. slide number for internal links)", "Not in DB", "Phase 8"),
        ("hyperlink_tooltip", "str", "A", "Hover tooltip text", "Not in DB", "Phase 8"),
        ("has_action", "bool", "A", "Whether element has click/hover action", "Not in DB", "Phase 8"),
        ("action_type", "str", "A", "hlinkClick/hlinkMouseOver/hlinkShowJump — action verb", "Not in DB", "Phase 8"),
        ("action_target_slide", "str", "A", "Target slide for internal navigation (first/last/next/prev/slideN)", "Not in DB", "Phase 8"),
        ("action_macro", "str", "A", "VBA macro name if action runs a macro", "Not in DB", "Phase 8"),
        ("action_program", "str", "A", "External program path if action launches a program", "Not in DB", "Phase 8"),
        ("run_hyperlink_mapping", "List[Dict]", "R", "Per-run hyperlink mappings: [{run_idx, rel_id, target}]", "Not in DB", "Phase 8"),
        # ── NEW: Hyperlink minutiae ──
        ("hover_hyperlink_rel_id", "str", "R", "Relationship ID for mouse-over hyperlink (hlinkMouseOver)", "Not in DB", "Phase 8"),
        ("hyperlink_history", "bool", "A", "Whether hyperlink updates history (history flag)", "Not in DB", "Phase 8"),
        ("hyperlink_highlight_click", "bool", "A", "Whether hyperlink shows highlight on click (highlightClick)", "Not in DB", "Phase 8"),
        ("action_verb", "str", "A", "OLE action verb if applicable", "Not in DB", "Phase 8"),
        ("shape_level_hyperlink", "Dict", "R", "Shape-level hyperlink mapping (on cNvPr, not on run)", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 20. SLIDE TRANSITIONS
    # ══════════════════════════════════════════════════════════════════════════
    ("20. SLIDE TRANSITIONS", [
        ("transition_type", "str", "A", "Transition preset: fade/push/wipe/split/blinds/checker/dissolve/...", "Not in DB", "Phase 8"),
        ("transition_duration", "int", "A", "Transition duration in ms", "Not in DB", "Phase 8"),
        ("transition_sound", "str", "R", "Relationship ID to transition sound", "Not in DB", "Phase 8"),
        ("advance_on_click", "bool", "A", "Advance to next slide on click", "Not in DB", "Phase 8"),
        ("advance_after_ms", "int", "A", "Auto-advance after N milliseconds (0 = no auto-advance)", "Not in DB", "Phase 8"),
        ("transition_raw", "str", "R", "Raw <mc:AlternateContent>/<p:transition> XML", "Not in DB", "Phase 8"),
        # ── NEW: Transition direction ──
        ("transition_direction", "str", "A", "Transition direction: l/r/u/d/horz/vert/etc.", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 21. SHAPE ANIMATIONS (Full Timing Graph)
    # ══════════════════════════════════════════════════════════════════════════
    ("21. SHAPE ANIMATIONS", [
        ("has_animation", "bool", "A", "Whether element has animation effect", "Not in DB", "Phase 8"),
        ("timing_xml_raw", "str", "R", "Raw <p:timing> XML block from slide — full animation tree", "Not in DB", "Phase 8"),
        ("animation_sequence", "List[Dict]", "A", "Ordered animation entries: [{shape_id, effect, trigger, delay, duration}]", "Not in DB", "Phase 8"),
        ("animation_effect_type", "str", "A", "entrance/exit/emphasis/motion_path", "Not in DB", "Phase 8"),
        ("animation_preset_class", "str", "A", "entr/exit/emph/path — OOXML preset class", "Not in DB", "Phase 8"),
        ("animation_preset_id", "int", "A", "Numeric preset ID within class", "Not in DB", "Phase 8"),
        ("animation_duration_ms", "int", "A", "Animation duration in ms", "Not in DB", "Phase 8"),
        ("animation_delay_ms", "int", "A", "Animation delay in ms", "Not in DB", "Phase 8"),
        ("animation_repeat_count", "str", "A", "Repeat count: numeric or 'indefinite'", "Not in DB", "Phase 8"),
        ("animation_repeat_until_end", "bool", "A", "Repeat until end of slide", "Not in DB", "Phase 8"),
        ("animation_trigger_type", "str", "A", "onClick/withPrevious/afterPrevious", "Not in DB", "Phase 8"),
        ("animation_trigger_shape_id", "int", "R", "Shape that triggers this animation", "Not in DB", "Phase 8"),
        ("animation_target_shape_id", "int", "R", "Target shape for this animation", "Not in DB", "Phase 8"),
        ("animation_target_text_range", "str", "A", "Target text range (paragraph/word/char level)", "Not in DB", "Phase 8"),
        ("animation_from_value", "str", "R", "Start value for property animation", "Not in DB", "Phase 8"),
        ("animation_to_value", "str", "R", "End value for property animation", "Not in DB", "Phase 8"),
        ("animation_by_value", "str", "R", "Delta value for property animation", "Not in DB", "Phase 8"),
        ("animation_motion_path", "str", "R", "SVG-style motion path for motion path animations", "Not in DB", "Phase 8"),
        ("animation_after_effect", "str", "A", "After-effect: none/hideOnClick/hideAfter/dimColor", "Not in DB", "Phase 8"),
        # ── NEW: Full timing graph ──
        ("build_by_paragraph", "bool", "A", "Animation builds by paragraph (not whole shape)", "Not in DB", "Phase 8"),
        ("timing_parallel_nodes", "List[Dict]", "R", "Parallel timing containers from <p:par>", "Not in DB", "Phase 8"),
        ("timing_sequence_nodes", "List[Dict]", "R", "Sequence timing containers from <p:seq>", "Not in DB", "Phase 8"),
        ("timing_exclusive_nodes", "List[Dict]", "R", "Exclusive timing containers from <p:excl>", "Not in DB", "Phase 8"),
        ("common_time_node_ids", "List[int]", "R", "Time node IDs from cTn id attributes", "Not in DB", "Phase 8"),
        ("start_condition_list", "List[Dict]", "R", "Start conditions: [{event, delay, trigger_ref}]", "Not in DB", "Phase 8"),
        ("end_condition_list", "List[Dict]", "R", "End conditions: [{event, delay, trigger_ref}]", "Not in DB", "Phase 8"),
        ("iterate_type", "str", "A", "Iteration type: el/wd/lt (element/word/letter)", "Not in DB", "Phase 8"),
        ("iterate_interval", "int", "A", "Iteration interval in ms", "Not in DB", "Phase 8"),
        ("animation_additive", "str", "A", "Additive behavior: base/sum/repl/mult/none", "Not in DB", "Phase 8"),
        ("animation_accumulate", "str", "A", "Accumulate behavior: none/always", "Not in DB", "Phase 8"),
        ("animation_override", "str", "A", "Override behavior: childStyle/masterStyle", "Not in DB", "Phase 8"),
        ("media_actions", "List[Dict]", "R", "Media play/pause/stop actions in timing tree", "Not in DB", "Phase 8"),
        ("sound_actions", "List[Dict]", "R", "Sound play/stop actions in timing tree", "Not in DB", "Phase 8"),
        ("hide_on_next_click", "bool", "A", "Whether shape hides on next click after animation", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 22. COLOR PROGRESSION (Style)
    # ══════════════════════════════════════════════════════════════════════════
    ("22. COLOR PROGRESSION (Style)", [
        ("color_strategy", "str", "A", "fixed/per_stage/gradient_across/theme_sequence", "Not in DB", "Phase 10"),
        ("stage_colors", "List[str]", "A", "Color hex per stage", "Not in DB", "Phase 10"),
        ("stage_color_scheme_refs", "List[str]", "A", "Theme refs per stage (accent1, accent2, ...)", "Not in DB", "Phase 10"),
        ("color_interpolation", "str", "A", "none/rgb_lerp/hsl_lerp/theme_cycle", "Not in DB", "Phase 10"),
        ("accent_color_usage", "Dict", "A", "Which accent colors map to which roles", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 23. CONNECTOR PROPERTIES
    # ══════════════════════════════════════════════════════════════════════════
    ("23. CONNECTOR PROPERTIES", [
        ("connector_type", "str", "A", "straight/elbow/curved/none", "Not in DB", "Phase 8"),
        ("connector_start_shape", "str", "A", "ID of start shape", "Not in DB", "Phase 8"),
        ("connector_end_shape", "str", "A", "ID of end shape", "Not in DB", "Phase 8"),
        ("connector_start_site", "int", "A", "Connection site index on start shape", "Not in DB", "Phase 8"),
        ("connector_end_site", "int", "A", "Connection site index on end shape", "Not in DB", "Phase 8"),
        ("connector_routing", "str", "A", "auto/manual", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 24. GROUP PROPERTIES
    # ══════════════════════════════════════════════════════════════════════════
    ("24. GROUP PROPERTIES", [
        ("group_child_count", "int", "A", "Number of children in group", "Not in DB", "Phase 8"),
        ("group_is_stage", "bool", "A", "Whether this group is a stage unit", "Derived from role", "Done"),
        ("group_transform_type", "str", "A", "identity/scaled/rotated/perspective", "Not in DB", "Phase 5"),
        ("group_chOff_x", "int", "R", "Child coordinate origin X", "layout_descriptor_json", "Done"),
        ("group_chOff_y", "int", "R", "Child coordinate origin Y", "layout_descriptor_json", "Done"),
        ("group_chExt_cx", "int", "R", "Child coordinate width", "layout_descriptor_json", "Done"),
        ("group_chExt_cy", "int", "R", "Child coordinate height", "layout_descriptor_json", "Done"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 25. TABLE PROPERTIES (Content-Level)
    # ══════════════════════════════════════════════════════════════════════════
    ("25. TABLE PROPERTIES", [
        ("table_rows", "int", "A", "Number of rows", "Not in DB", "Phase 8"),
        ("table_cols", "int", "A", "Number of columns", "Not in DB", "Phase 8"),
        ("table_cell_widths", "List[int]", "A", "Column widths in EMU", "Not in DB", "Phase 8"),
        ("table_cell_heights", "List[int]", "A", "Row heights in EMU", "Not in DB", "Phase 8"),
        ("table_style_id", "str", "A", "Table style GUID", "Not in DB", "Phase 8"),
        ("table_cell_text", "List[List[Dict]]", "R", "Per-cell text runs: [[{text, runs}]] — row-major", "Not in DB", "Phase 8"),
        ("table_row_span", "List[List[int]]", "R", "Per-cell rowSpan values", "Not in DB", "Phase 8"),
        ("table_col_span", "List[List[int]]", "R", "Per-cell gridSpan values", "Not in DB", "Phase 8"),
        ("table_cell_margins", "List[List[Dict]]", "R", "Per-cell {left, top, right, bottom} margins in EMU", "Not in DB", "Phase 8"),
        ("table_cell_valign", "List[List[str]]", "R", "Per-cell vertical alignment: t/ctr/b", "Not in DB", "Phase 8"),
        ("table_cell_fill", "List[List[Dict]]", "R", "Per-cell fill {type, color, transparency}", "Not in DB", "Phase 10"),
        ("table_cell_borders", "List[List[Dict]]", "R", "Per-cell border per side {left, top, right, bottom: {color, width, dash}}", "Not in DB", "Phase 10"),
        ("table_banded_rows", "bool", "A", "Banded row formatting enabled", "Not in DB", "Phase 8"),
        ("table_banded_cols", "bool", "A", "Banded column formatting enabled", "Not in DB", "Phase 8"),
        ("table_first_row", "bool", "A", "First row special formatting", "Not in DB", "Phase 8"),
        ("table_last_row", "bool", "A", "Last row special formatting", "Not in DB", "Phase 8"),
        ("table_first_col", "bool", "A", "First column special formatting", "Not in DB", "Phase 8"),
        ("table_last_col", "bool", "A", "Last column special formatting", "Not in DB", "Phase 8"),
        # ── NEW: Table minutiae ──
        ("table_cell_text_body", "List[List[Dict]]", "R", "Per-cell full text body: [[{paragraphs, bodyPr}]]", "Not in DB", "Phase 8"),
        ("table_hMerge", "List[List[bool]]", "R", "Per-cell horizontal merge continuation flag", "Not in DB", "Phase 8"),
        ("table_vMerge", "List[List[bool]]", "R", "Per-cell vertical merge continuation flag", "Not in DB", "Phase 8"),
        ("table_grid_raw", "str", "R", "Raw <a:tblGrid> XML", "Not in DB", "Phase 8"),
        ("table_style_options_raw", "str", "R", "Raw table style option attributes", "Not in DB", "Phase 8"),
        ("table_style_override_fragments", "str", "R", "Table style override XML fragments", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 26. CHART PROPERTIES (Content-Level)
    # ══════════════════════════════════════════════════════════════════════════
    ("26. CHART PROPERTIES", [
        ("chart_type", "str", "A", "bar/line/pie/scatter/area/radar/stock/surface/doughnut/bubble/combo/...", "Not in DB", "Phase 8"),
        ("chart_data_ref", "str", "R", "Reference to embedded chart data (xlsx part)", "Not in DB", "Phase 8"),
        ("embedded_workbook_path", "str", "R", "Path to embedded Excel workbook inside package", "Not in DB", "Phase 8"),
        ("chart_style_id", "int", "A", "Chart style number", "Not in DB", "Phase 10"),
        ("chart_color_style", "int", "A", "Chart color style number", "Not in DB", "Phase 10"),
        ("chart_series_formulas", "List[str]", "R", "Series formula references (e.g. Sheet1!$B$2:$B$5)", "Not in DB", "Phase 8"),
        ("chart_category_refs", "List[str]", "R", "Category axis references", "Not in DB", "Phase 8"),
        ("chart_value_refs", "List[str]", "R", "Value axis references", "Not in DB", "Phase 8"),
        ("chart_axis_definitions", "List[Dict]", "R", "Axis configs: [{type, min, max, majorUnit, minorUnit, title, numFmt}]", "Not in DB", "Phase 8"),
        ("chart_legend_position", "str", "A", "Legend position: b/t/l/r/tr/none", "Not in DB", "Phase 8"),
        ("chart_data_labels", "Dict", "A", "Data label settings: {showVal, showCat, showPct, showSerName, numFmt}", "Not in DB", "Phase 8"),
        ("chart_number_formats", "List[str]", "R", "Number format strings per series/axis", "Not in DB", "Phase 8"),
        ("chart_plot_area_fill", "Dict", "A", "Plot area fill properties", "Not in DB", "Phase 10"),
        ("chart_title_text", "str", "A", "Chart title text content", "Not in DB", "Phase 8"),
        ("chart_subtitle_text", "str", "A", "Chart subtitle text content", "Not in DB", "Phase 8"),
        # ── NEW: Chart minutiae ──
        ("chart_part_uri", "str", "R", "Full part URI for chart XML within package", "Not in DB", "Phase 8"),
        ("chart_external_data_link", "str", "R", "External workbook link if chart data is linked (not embedded)", "Not in DB", "Phase 8"),
        ("chart_trendlines", "List[Dict]", "R", "Trendline defs per series: [{type, order, period, forward, backward}]", "Not in DB", "Phase 8"),
        ("chart_error_bars", "List[Dict]", "R", "Error bar defs per series: [{type, direction, value}]", "Not in DB", "Phase 8"),
        ("chart_up_down_bars", "Dict", "R", "Up/down bar formatting for stock/combo charts", "Not in DB", "Phase 8"),
        ("chart_hi_low_lines", "Dict", "R", "Hi-low line formatting for stock charts", "Not in DB", "Phase 8"),
        ("chart_secondary_axis", "bool", "A", "Whether secondary axis is present", "Not in DB", "Phase 8"),
        ("chart_axis_scaling", "List[Dict]", "R", "Per-axis: {min, max, majorUnit, minorUnit, logBase, orientation}", "Not in DB", "Phase 8"),
        ("chart_axis_crossing", "List[Dict]", "R", "Per-axis: {crossesAt, crossBetween}", "Not in DB", "Phase 8"),
        ("chartSpace_raw", "str", "R", "Raw <c:chartSpace> XML fallback for full roundtrip", "Not in DB", "Phase 8"),
        ("chart_style_part_ref", "str", "R", "Reference to chart style part if separate", "Not in DB", "Phase 10"),
        ("chart_color_style_part_ref", "str", "R", "Reference to chart color style part if separate", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 27. SMARTART (Preserve or Flatten)
    # ══════════════════════════════════════════════════════════════════════════
    ("27. SMARTART", [
        ("smartart_layout_type", "str", "A", "SmartArt layout identifier", "Not in DB", "Phase 8"),
        ("smartart_node_count", "int", "A", "Number of SmartArt nodes", "Not in DB", "Phase 8"),
        # ── NEW: Full SmartArt preservation ──
        ("smartart_diagram_data_part", "str", "R", "Reference to diagrams/data.xml part", "Not in DB", "Phase 8"),
        ("smartart_layout_def_part", "str", "R", "Reference to diagrams/layout.xml part", "Not in DB", "Phase 8"),
        ("smartart_style_part", "str", "R", "Reference to diagrams/style.xml part", "Not in DB", "Phase 8"),
        ("smartart_color_part", "str", "R", "Reference to diagrams/colors.xml part", "Not in DB", "Phase 8"),
        ("smartart_node_hierarchy", "List[Dict]", "R", "Node IDs and parent-child hierarchy", "Not in DB", "Phase 8"),
        ("smartart_node_text", "List[Dict]", "R", "Text content per node: [{node_id, text, runs}]", "Not in DB", "Phase 8"),
        ("smartart_assistant_nodes", "List[str]", "R", "Org-chart assistant node IDs", "Not in DB", "Phase 8"),
        ("smartart_quick_style", "str", "A", "Quick style mapping ID", "Not in DB", "Phase 8"),
        ("smartart_quick_color", "str", "A", "Quick color mapping ID", "Not in DB", "Phase 8"),
        ("smartart_flattened", "bool", "A", "Whether SmartArt was flattened to shapes (with loss accounting)", "Not in DB", "Phase 8"),
        ("smartart_loss_log", "List[str]", "R", "What was lost in flattening (for round-trip awareness)", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 28. OLE / EMBEDDED PACKAGES (Deep)
    # ══════════════════════════════════════════════════════════════════════════
    ("28. OLE & EMBEDDED PACKAGES", [
        ("ole_prog_id", "str", "A", "OLE program ID (Excel.Sheet.12, etc.)", "Not in DB", "Phase 8"),
        ("ole_is_linked", "bool", "A", "Whether OLE object is linked vs embedded", "Not in DB", "Phase 8"),
        # ── NEW: Deep OLE ──
        ("ole_part_uri", "str", "R", "OLE object part URI inside package", "Not in DB", "Phase 8"),
        ("ole_embedded_package_path", "str", "R", "Embedded package path (e.g. ppt/embeddings/oleObject1.bin)", "Not in DB", "Phase 8"),
        ("ole_linked_target_path", "str", "R", "External linked file path for linked OLE objects", "Not in DB", "Phase 8"),
        ("ole_icon_image_ref", "str", "R", "Relationship ID to icon image for display-as-icon", "Not in DB", "Phase 8"),
        ("ole_display_as_icon", "bool", "A", "Whether OLE object displays as icon (not content)", "Not in DB", "Phase 8"),
        ("ole_update_mode", "str", "A", "Update mode: auto/manual", "Not in DB", "Phase 8"),
        ("ole_preview_image", "str", "R", "Preview/thumbnail image rel ID", "Not in DB", "Phase 8"),
        ("ole_activation_verb", "str", "R", "Activation verb stored (open/edit/etc.)", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 29. NOTES, COMMENTS & PRESENTATION FEATURES
    # ══════════════════════════════════════════════════════════════════════════
    ("29. NOTES, COMMENTS & PRESENTATION FEATURES", [
        ("notes_slide_text", "str", "R", "Speaker notes text content (from notesSlide part)", "Not in DB", "Phase 8"),
        ("notes_slide_rel_id", "str", "R", "Relationship ID to notes slide part", "Not in DB", "Phase 8"),
        ("notes_master_ref", "str", "R", "Reference to notes master part", "Not in DB", "Phase 8"),
        ("comments", "List[Dict]", "R", "Legacy comments: [{author, text, date, x, y}]", "Not in DB", "Phase 8"),
        ("comment_authors", "List[Dict]", "R", "Comment author registry: [{id, name, initials, clrIdx}]", "Not in DB", "Phase 8"),
        ("modern_comments", "List[Dict]", "R", "Modern comments (Office 365): [{id, author, text, replies[], resolved}]", "Not in DB", "Phase 8"),
        ("section_name", "str", "A", "Presentation section this slide belongs to", "Not in DB", "Phase 8"),
        ("section_index", "int", "A", "Section index (0-based)", "Not in DB", "Phase 8"),
        ("custom_show_membership", "List[str]", "A", "Which custom shows include this slide", "Not in DB", "Phase 8"),
        ("handout_master_ref", "str", "R", "Reference to handout master part", "Not in DB", "Phase 8"),
        ("presenter_notes_raw", "str", "R", "Raw notes slide XML for roundtrip", "Not in DB", "Phase 8"),
        # ── NEW: Deeper notes/comments ──
        ("notes_placeholders", "List[Dict]", "R", "Notes slide placeholders: [{type, idx, text, bodyPr}]", "Not in DB", "Phase 8"),
        ("comment_positions", "List[Dict]", "R", "Comment anchor positions: [{id, x, y}] on slide", "Not in DB", "Phase 8"),
        ("review_metadata", "Dict", "R", "Review state metadata (if tracked changes present)", "Not in DB", "Phase 8"),
        ("task_mention_extensions", "List[Dict]", "R", "Modern task/mention-style extensions (Office 365 @mentions)", "Not in DB", "Phase 8"),
        ("custom_show_definitions", "List[Dict]", "R", "Custom show defs: [{name, slide_list}]", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 30. THEME FIDELITY (Deep)
    # ══════════════════════════════════════════════════════════════════════════
    ("30. THEME FIDELITY", [
        ("theme_color_scheme", "Dict", "M", "Full color scheme: {dk1, lt1, dk2, lt2, accent1-6, hlink, folHlink} — required for color resolution", "Not in DB", "Phase 10"),
        ("theme_font_scheme", "Dict", "A", "Font scheme: {majorFont: {latin, ea, cs}, minorFont: {latin, ea, cs}}", "Not in DB", "Phase 10"),
        ("theme_format_scheme", "Dict", "R", "Format scheme: fill/line/effect style lists", "Not in DB", "Phase 10"),
        ("theme_object_defaults", "Dict", "R", "Default shape/line/text formatting from theme", "Not in DB", "Phase 10"),
        ("theme_effect_styles", "List[Dict]", "R", "Effect style list from theme", "Not in DB", "Phase 10"),
        ("table_styles_part", "str", "R", "Reference to tableStyles.xml part", "Not in DB", "Phase 10"),
        ("theme_image_refs", "List[str]", "R", "Image references within theme (background fills, etc.)", "Not in DB", "Phase 10"),
        ("master_color_map", "Dict", "M", "Master slide color map: {bg1->lt1, tx1->dk1, ...} — required for scheme color resolution", "Not in DB", "Phase 10"),
        ("slide_color_map_override", "Dict", "R", "Per-slide color map override (clrMapOvr)", "Not in DB", "Phase 10"),
        # ── NEW: Style matrix and theme depth ──
        ("style_matrix_line_ref", "Dict", "R", "Per-shape lineRef from style matrix: {idx, color}", "Not in DB", "Phase 10"),
        ("style_matrix_fill_ref", "Dict", "R", "Per-shape fillRef from style matrix: {idx, color}", "Not in DB", "Phase 10"),
        ("style_matrix_effect_ref", "Dict", "R", "Per-shape effectRef from style matrix: {idx, color}", "Not in DB", "Phase 10"),
        ("style_matrix_font_ref", "Dict", "R", "Per-shape fontRef from style matrix: {idx, color}", "Not in DB", "Phase 10"),
        ("theme_overrides_slide", "Dict", "R", "Theme override at slide level", "Not in DB", "Phase 10"),
        ("theme_overrides_layout", "Dict", "R", "Theme override at layout level", "Not in DB", "Phase 10"),
        ("theme_overrides_master", "Dict", "R", "Theme override at master level", "Not in DB", "Phase 10"),
        ("scheme_color_transforms", "List[Dict]", "R", "Transform stack per scheme color: [{tint, shade, lumMod, lumOff, satMod, alpha, ...}]", "Not in DB", "Phase 10"),
        ("default_text_styles", "Dict", "R", "Default text styles from theme: {defPPr, lvl1pPr-lvl9pPr}", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 31. PRESENTATION-WIDE PROPERTIES (NEW BUCKET)
    # ══════════════════════════════════════════════════════════════════════════
    ("31. PRESENTATION-WIDE PROPERTIES", [
        ("presentation_pr_raw", "str", "R", "Raw <p:presentationPr> XML", "Not in DB", "Phase 8"),
        ("print_properties", "Dict", "R", "Print settings from <p:prnPr>: {colorMode, frameSlides, hiddenSlides, scaleToFit}", "Not in DB", "Phase 8"),
        ("default_text_style", "Dict", "R", "Presentation-level default text style <p:defaultTextStyle>", "Not in DB", "Phase 10"),
        ("embed_true_type_fonts", "bool", "A", "Whether TrueType fonts are embedded in package", "Not in DB", "Phase 8"),
        ("save_subset_fonts", "bool", "A", "Whether embedded fonts are subset (only used glyphs)", "Not in DB", "Phase 8"),
        ("presentation_rtl", "bool", "A", "Right-to-left presentation flag", "Not in DB", "Phase 8"),
        ("show_special_pls_on_title_sld", "bool", "A", "Show special placeholders on title slide", "Not in DB", "Phase 8"),
        ("first_slide_num", "int", "A", "First slide number (affects slide number placeholders)", "Not in DB", "Phase 8"),
        ("server_zoom", "float", "R", "Server zoom percentage (for web display)", "Not in DB", "Phase 8"),
        ("remove_personal_info_on_save", "bool", "A", "Whether personal info is stripped on save", "Not in DB", "Phase 8"),
        ("strict_first_and_last_chars", "Dict", "R", "Strict first/last character rules (CJK)", "Not in DB", "Phase 8"),
        ("compat_mode", "str", "A", "Compatibility mode: current/2007/2010/2013/etc.", "Not in DB", "Phase 8"),
        ("modify_verifier", "Dict", "R", "Password/hash for modify protection", "Not in DB", "Phase 8"),
        ("slideshow_type", "str", "A", "Slideshow mode: presented/browsed/kiosk", "Not in DB", "Phase 8"),
        ("slideshow_loop", "bool", "A", "Loop slideshow continuously", "Not in DB", "Phase 8"),
        ("slideshow_show_narration", "bool", "A", "Show narration during slideshow", "Not in DB", "Phase 8"),
        ("slideshow_show_animation", "bool", "A", "Show animations during slideshow", "Not in DB", "Phase 8"),
        ("slideshow_pen_color", "str", "A", "Pen color for slideshow annotations", "Not in DB", "Phase 8"),
        ("slideshow_use_timings", "bool", "A", "Use rehearsed timings", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 32. EMBEDDED FONTS (NEW BUCKET)
    # ══════════════════════════════════════════════════════════════════════════
    ("32. EMBEDDED FONTS", [
        ("embedded_font_list", "List[Dict]", "R", "Embedded font defs: [{family, pitchFamily, charset, panose}]", "Not in DB", "Phase 8"),
        ("embedded_font_regular_ref", "str", "R", "Rel ID to embedded regular font binary", "Not in DB", "Phase 8"),
        ("embedded_font_bold_ref", "str", "R", "Rel ID to embedded bold font binary", "Not in DB", "Phase 8"),
        ("embedded_font_italic_ref", "str", "R", "Rel ID to embedded italic font binary", "Not in DB", "Phase 8"),
        ("embedded_font_bold_italic_ref", "str", "R", "Rel ID to embedded bold-italic font binary", "Not in DB", "Phase 8"),
        ("embedded_font_subset_data_ref", "str", "R", "Rel ID to subset character data", "Not in DB", "Phase 8"),
        ("theme_font_to_embedded_resolution", "Dict", "R", "Mapping of theme font refs to embedded font parts", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 33. SECTIONS, CUSTOM SHOWS, TAGS, GUIDES & MISC (NEW BUCKET)
    # ══════════════════════════════════════════════════════════════════════════
    ("33. SECTIONS, GUIDES, TAGS & MISC", [
        ("section_list", "List[Dict]", "R", "All sections: [{name, firstSlideId, extUri}]", "Not in DB", "Phase 8"),
        ("custom_show_list", "List[Dict]", "R", "Custom show defs: [{name, id, slides[]}]", "Not in DB", "Phase 8"),
        ("shape_tags", "List[Dict]", "R", "Tags attached to shapes: [{tag_name, value}]", "Not in DB", "Phase 8"),
        ("slide_tags", "List[Dict]", "R", "Tags attached to slide: [{tag_name, value}]", "Not in DB", "Phase 8"),
        ("guide_list", "List[Dict]", "R", "Drawing guides: [{orient, pos}] in EMU", "Not in DB", "Phase 8"),
        ("grid_spacing", "int", "R", "Grid spacing in EMU", "Not in DB", "Phase 8"),
        ("header_footer_settings", "Dict", "R", "Header/footer config: {hdr, ftr, dt, sldNum, text values}", "Not in DB", "Phase 8"),
        ("kiosk_mode_settings", "Dict", "R", "Kiosk slideshow settings: {restartAfterMs}", "Not in DB", "Phase 8"),
        ("ink_annotations", "List[Dict]", "R", "Slideshow ink target/pen annotation data", "Not in DB", "Phase 8"),
        ("photo_album_metadata", "Dict", "R", "Photo album settings: {bw, showCaptions, layout, etc.}", "Not in DB", "Phase 8"),
        ("outline_view_props", "Dict", "R", "Outline view properties", "Not in DB", "Phase 8"),
        ("sorter_view_props", "Dict", "R", "Slide sorter view properties", "Not in DB", "Phase 8"),
        ("notes_view_props", "Dict", "R", "Notes view properties", "Not in DB", "Phase 8"),
        ("slide_sync_props", "Dict", "R", "Slide synchronization properties (for linked presentations)", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 34. EXTENSIONS & COMPATIBILITY MARKUP (NEW BUCKET)
    # ══════════════════════════════════════════════════════════════════════════
    ("34. EXTENSIONS & COMPATIBILITY MARKUP", [
        ("presentation_ext_lst", "str", "R", "Raw <p:extLst> on presentation element", "Not in DB", "Phase 8"),
        ("master_ext_lst", "str", "R", "Raw <p:extLst> on slide master", "Not in DB", "Phase 8"),
        ("layout_ext_lst", "str", "R", "Raw <p:extLst> on slide layout", "Not in DB", "Phase 8"),
        ("slide_ext_lst", "str", "R", "Raw <p:extLst> on slide element", "Not in DB", "Phase 8"),
        ("shape_ext_lst", "str", "R", "Raw <a:extLst> on individual shapes", "Not in DB", "Phase 8"),
        ("placeholder_ext_lst", "str", "R", "Raw <p:extLst> on placeholder elements", "Not in DB", "Phase 8"),
        ("namespace_declarations", "List[Dict]", "R", "All namespace declarations used: [{prefix, uri}]", "Not in DB", "Phase 8"),
        ("mc_alternate_content", "List[Dict]", "R", "Markup Compatibility AlternateContent blocks: [{choice_ns, choice_xml, fallback_xml}]", "Not in DB", "Phase 8"),
        ("unknown_extension_elements", "List[Dict]", "R", "Unknown ext elements preserved: [{parent_xpath, uri, raw_xml}]", "Not in DB", "Phase 8"),
        ("office_version_payloads", "List[Dict]", "R", "Office-version-specific feature payloads: [{version, uri, raw_xml}]", "Not in DB", "Phase 8"),
        ("raw_ext_by_parent_object", "Dict", "R", "All extension payloads keyed by parent object path", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 35. STRICT vs TRANSITIONAL & LEGACY COMPAT (NEW BUCKET)
    # ══════════════════════════════════════════════════════════════════════════
    ("35. STRICT vs TRANSITIONAL & LEGACY", [
        ("namespace_form", "str", "A", "strict/transitional — detected from root namespace URI", "Not in DB", "Phase 8"),
        ("is_strict_ooxml", "bool", "A", "Whether file uses ISO Strict OOXML namespaces", "Not in DB", "Phase 8"),
        ("legacy_compatibility_markup", "str", "R", "Legacy compatibility markup from older PowerPoint versions", "Not in DB", "Phase 8"),
        ("imported_content_format", "str", "A", "Format of imported content: native/binary/openxml2007/transitional", "Not in DB", "Phase 8"),
        ("deprecated_drawing_payloads", "List[Dict]", "R", "Deprecated/legacy VML or other drawing payloads", "Not in DB", "Phase 8"),
        ("fallback_representations", "List[Dict]", "R", "Fallback representations for features not in target format", "Not in DB", "Phase 8"),
        ("strict_to_transitional_mappings", "Dict", "R", "Namespace URI mappings for strict-to-transitional conversion", "Not in DB", "Phase 8"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 36. ROUNDTRIP SAFETY LAYER
    # ══════════════════════════════════════════════════════════════════════════
    ("36. ROUNDTRIP SAFETY LAYER", [
        ("raw_slide_xml", "str", "R", "Complete raw slide XML for last-resort roundtrip", "Not in DB", "Phase 8"),
        ("raw_shape_xml", "str", "R", "Complete raw shape XML per element", "Not in DB", "Phase 8"),
        ("raw_theme_xml", "str", "R", "Complete raw theme XML", "Not in DB", "Phase 10"),
        ("raw_layout_xml", "str", "R", "Complete raw slide layout XML", "Not in DB", "Phase 8"),
        ("raw_master_xml", "str", "R", "Complete raw slide master XML", "Not in DB", "Phase 8"),
        ("unknown_namespace_fragments", "List[Dict]", "R", "XML fragments from unrecognized namespaces: [{ns, parent_xpath, xml}]", "Not in DB", "Phase 8"),
        ("unsupported_element_blobs", "List[Dict]", "R", "Unsupported element XML keyed by parent: [{parent_id, element_tag, xml}]", "Not in DB", "Phase 8"),
    ]),
]


def main():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Template Genome"

    # Headers
    headers = ["Category", "Field Name", "Data Type", "M/A/U/R", "Description", "Current DB Status", "Target Phase"]
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER

    # Column widths
    ws.column_dimensions["A"].width = 45
    ws.column_dimensions["B"].width = 40
    ws.column_dimensions["C"].width = 14
    ws.column_dimensions["D"].width = 10
    ws.column_dimensions["E"].width = 75
    ws.column_dimensions["F"].width = 30
    ws.column_dimensions["G"].width = 14

    row = 2
    total_fields = 0

    for cat_name, fields in GENOME:
        # Category header row
        cell = ws.cell(row=row, column=1, value=cat_name)
        cell.font = CAT_FONT
        cell.fill = CAT_FILL
        for col in range(1, 8):
            ws.cell(row=row, column=col).fill = CAT_FILL
            ws.cell(row=row, column=col).border = THIN_BORDER
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=7)
        row += 1

        for field_name, dtype, maur, desc, db_status, phase in fields:
            ws.cell(row=row, column=1, value=cat_name.split(". ", 1)[1] if ". " in cat_name else cat_name)
            ws.cell(row=row, column=2, value=field_name)
            ws.cell(row=row, column=3, value=dtype)
            ws.cell(row=row, column=4, value=maur)
            ws.cell(row=row, column=5, value=desc)
            ws.cell(row=row, column=6, value=db_status)
            ws.cell(row=row, column=7, value=phase)

            # Color by M/A/U/R
            fill_key = maur.split("/")[0]  # Handle "A/U"
            fill = FILLS.get(fill_key, FILLS["A"])
            for col in range(1, 8):
                c = ws.cell(row=row, column=col)
                c.fill = fill
                c.border = THIN_BORDER
                c.alignment = Alignment(vertical="center", wrap_text=True)

            row += 1
            total_fields += 1

    # ── Summary section ──
    row += 1
    ws.cell(row=row, column=1, value="TOTAL FIELDS").font = Font(bold=True, size=12)
    ws.cell(row=row, column=2, value=total_fields).font = Font(bold=True, size=12)

    # Count by classification
    row += 1
    counts = {"M": 0, "A": 0, "U": 0, "R": 0, "A/U": 0}
    for _, fields in GENOME:
        for _, _, maur, _, _, _ in fields:
            counts[maur] = counts.get(maur, 0) + 1

    for label, color_desc in [("M (Mandatory)", "Blocks Apply & Learn until populated"),
                               ("A (Auto-detected)", "System fills automatically"),
                               ("A/U (Auto or User)", "Auto with user override"),
                               ("U (User-annotated)", "User must provide"),
                               ("R (Raw preserved)", "Roundtrip fidelity / fallback")]:
        key = label.split(" ")[0]
        ws.cell(row=row, column=1, value=label)
        ws.cell(row=row, column=2, value=counts.get(key, 0))
        ws.cell(row=row, column=3, value=color_desc)
        fill_key = key.split("/")[0]
        for col in range(1, 4):
            ws.cell(row=row, column=col).fill = FILLS.get(fill_key, FILLS["A"])
            ws.cell(row=row, column=col).border = THIN_BORDER
        row += 1

    # Phase summary
    row += 1
    ws.cell(row=row, column=1, value="FIELDS BY PHASE").font = Font(bold=True, size=12)
    row += 1
    phase_counts = {}
    for _, fields in GENOME:
        for _, _, _, _, _, phase in fields:
            phase_counts[phase] = phase_counts.get(phase, 0) + 1
    for phase in sorted(phase_counts.keys()):
        ws.cell(row=row, column=1, value=phase)
        ws.cell(row=row, column=2, value=phase_counts[phase])
        for col in range(1, 3):
            ws.cell(row=row, column=col).border = THIN_BORDER
        row += 1

    # NEW vs EXISTING summary
    row += 1
    ws.cell(row=row, column=1, value="NEW vs EXISTING FIELDS").font = Font(bold=True, size=12)
    row += 1
    new_count = 0
    existing_count = 0
    for _, fields in GENOME:
        for _, _, _, _, db_status, _ in fields:
            if db_status.startswith("Not in DB"):
                new_count += 1
            else:
                existing_count += 1
    ws.cell(row=row, column=1, value="Already in DB / Done")
    ws.cell(row=row, column=2, value=existing_count)
    for col in range(1, 3):
        ws.cell(row=row, column=col).border = THIN_BORDER
    row += 1
    ws.cell(row=row, column=1, value="NEW (to be added)")
    ws.cell(row=row, column=2, value=new_count)
    for col in range(1, 3):
        ws.cell(row=row, column=col).border = THIN_BORDER

    # Freeze panes
    ws.freeze_panes = "A2"

    # Auto-filter
    ws.auto_filter.ref = f"A1:G{row}"

    out_path = Path(__file__).parent.parent / "output" / "template_genome.xlsx"
    out_path.parent.mkdir(exist_ok=True)
    wb.save(str(out_path))
    print(f"Saved: {out_path}")
    print(f"Total fields: {total_fields}")
    print(f"Categories: {len(GENOME)}")
    print(f"Already in DB: {existing_count}")
    print(f"New fields: {new_count}")

    # Print mandatory fields
    mandatory = []
    for cat, fields in GENOME:
        for name, _, maur, desc, _, _ in fields:
            if maur == "M":
                mandatory.append(f"  {name}: {desc}")
    print(f"\nMandatory fields ({len(mandatory)}):")
    for m in mandatory:
        print(m)


if __name__ == "__main__":
    main()
