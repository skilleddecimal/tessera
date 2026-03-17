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

    # ══════════════════════════════════════════════════════════════════════════
    # 37. INFOGRAPHIC TYPE-SPECIFIC GEOMETRY — BASELINE (ALL TYPES)
    # ══════════════════════════════════════════════════════════════════════════
    ("37. TYPE-SPECIFIC: BASELINE (ALL TYPES)", [
        # ── Global frame ──
        ("infographic_type", "str", "A/U", "Detected or user-specified infographic type (funnel, chevron, pyramid, radial, etc.)", "slide_analyzer", "Phase 10"),
        ("infographic_subtype", "str", "A/U", "More specific variant (classic_funnel, inverted_funnel, 3d_funnel, etc.)", "Not in DB", "Phase 10"),
        ("slide_coordinate_system", "str", "A", "Coordinate system: EMU origin top-left, Y-down, X-right", "Implicit", "Phase 10"),
        ("z_order_sequence", "List[int]", "A", "XML append order of all shapes (determines rendering layer)", "Not in DB", "Phase 10"),
        # ── Object frame (per shape) ──
        ("object_bbox", "Dict", "A", "Bounding box: {x, y, cx, cy} in EMU — position and size of every object", "shape_elements", "Phase 5"),
        ("object_center", "Dict", "A", "Center point: {x, y} computed from bbox — used for alignment and symmetry checks", "Not in DB", "Phase 10"),
        ("object_rotation", "float", "A", "Rotation in degrees from xfrm rot attribute (60000ths of a degree in OOXML)", "UnitInfo.rot + raw_positions", "Done"),
        ("object_flip_h", "bool", "A", "Horizontal flip flag from xfrm", "UnitInfo.flipH + raw_positions", "Done"),
        ("object_flip_v", "bool", "A", "Vertical flip flag from xfrm", "UnitInfo.flipV + raw_positions", "Done"),
        ("local_coordinate_system", "Dict", "R", "Group-local transform: {chOff_x, chOff_y, chExt_cx, chExt_cy} — child space mapping", "shape_elements", "Phase 5"),
        ("group_parent_id", "str", "A", "ID of containing group shape (or None for top-level shapes)", "shape_elements", "Phase 2"),
        ("group_local_transform", "Dict", "R", "Transform relative to parent group: off/ext within parent's child space", "shape_elements", "Phase 5"),
        ("clipping_mask_bbox", "Dict", "R", "Clipping rectangle if shape is clipped by parent group or mask", "Not in DB", "Phase 10"),
        # ── Geometry source ──
        ("geometry_source", "str", "A", "preset (prstGeom) or custom (custGeom) — determines how shape outline is defined", "Not in DB", "Phase 10"),
        ("preset_shape_type", "str", "A", "prstGeom preset name: rect, roundRect, ellipse, chevron, funnel, etc.", "shape_elements", "Phase 5"),
        ("custom_path_data", "str", "R", "Full custGeom path commands as serialized string — the actual shape outline", "Not in DB", "Phase 10"),
        # ── Path model ──
        ("path_commands", "List[Dict]", "R", "Ordered path segments: [{type: moveTo/lineTo/arcTo/cubicBezTo, coords: [...]}]", "Not in DB", "Phase 10"),
        ("path_close_state", "bool", "A", "Whether path is closed (filled shape) or open (line/connector)", "Not in DB", "Phase 10"),
        ("path_fill_rule", "str", "A", "Fill rule: norm (non-zero winding) or none", "Not in DB", "Phase 10"),
        ("path_segment_count", "int", "A", "Number of discrete path segments — complexity indicator", "Not in DB", "Phase 10"),
        # ── Adjustment model ──
        ("adjust_handles", "List[Dict]", "A", "All adjustment handle values: [{name: adj1, value: 50000, ...}] — parametric shape control", "Not in DB", "Phase 10"),
        ("adjust_guide_formulas", "List[str]", "R", "Guide formulas from custGeom avLst/gdLst — mathematical relationships between handles", "Not in DB", "Phase 10"),
        ("inscribed_text_rect", "Dict", "A", "Text-safe rectangle inside shape: {l, t, r, b} in shape-local coordinates", "Not in DB", "Phase 10"),
        ("connection_sites", "List[Dict]", "A", "Connector attachment points: [{x, y, angle}] on shape perimeter", "Not in DB", "Phase 10"),
        # ── Topology ──
        ("child_ordering", "List[int]", "A", "Order of children within group (affects rendering and z-layer)", "shape_elements", "Phase 5"),
        ("overlap_order", "List[int]", "A", "Visual overlap precedence: which shapes render in front of which", "Not in DB", "Phase 10"),
        ("containment_parent", "str", "A", "Logical containment: which shape visually contains this one (may differ from XML parent)", "Not in DB", "Phase 10"),
        ("anchor_points", "List[Dict]", "A", "Named anchor positions on shape for attaching other elements: [{name, x, y}]", "Not in DB", "Phase 10"),
        ("attachment_points", "List[Dict]", "A", "Points where this shape attaches to other shapes: [{target_id, local_x, local_y}]", "Not in DB", "Phase 10"),
        # ── Symmetry ──
        ("symmetry_vertical", "bool", "A", "Whether shape/layout has vertical axis symmetry", "Not in DB", "Phase 10"),
        ("symmetry_horizontal", "bool", "A", "Whether shape/layout has horizontal axis symmetry", "Not in DB", "Phase 10"),
        ("symmetry_radial", "bool", "A", "Whether shape/layout has radial symmetry (rotational invariance)", "Not in DB", "Phase 10"),
        ("symmetry_axis_location", "Dict", "A", "Position of symmetry axis: {x, y, angle} — center line for mirror operations", "Not in DB", "Phase 10"),
        # ── Normalized ratios ──
        ("ratio_to_parent", "Dict", "A", "Shape dimensions as ratio of parent: {x_ratio, y_ratio, cx_ratio, cy_ratio}", "Not in DB", "Phase 10"),
        ("ratio_to_slide", "Dict", "A", "Shape dimensions as ratio of slide: {x_ratio, y_ratio, cx_ratio, cy_ratio}", "Not in DB", "Phase 10"),
        # ── Visual taper (opaque/non-identity transforms) ──
        ("structural_core_visual_ratios", "List[float]", "A", "Per-stage visual width of structural core shape as ratio of max — the actual taper curve the eye sees", "Not in DB", "Phase 10"),
        ("structural_core_fractions", "List[float]", "A", "Per-stage structural core ext / parent chExt — fraction of child space occupied by core shape", "Not in DB", "Phase 10"),
        # ── Governance-Tactical Generation (Shape-First Phase C) ──
        ("governance_envelope", "Dict", "A", "Bounding region {x,y,cx,cy} in EMU — all stages must fit within this envelope", "canonical_geometry.envelope", "Phase C"),
        ("governance_taper_angle_left", "float", "A", "Left wall angle in degrees — width at Y = top_width - y_offset * tan(angle)", "type_specific.funnel_left_wall_angle", "Phase C"),
        ("governance_taper_angle_right", "float", "A", "Right wall angle in degrees — may differ from left for asymmetric tapers", "type_specific.funnel_right_wall_angle", "Phase C"),
        ("governance_outer_radius", "float", "A", "Outer radius for radial layouts in EMU — stages distributed at this radius from center", "type_specific.cycle_outer_radius", "Phase C"),
        ("governance_inner_radius", "float", "A", "Inner radius for radial layouts — defines ring width for donut/ring types", "type_specific.cycle_inner_radius", "Phase C"),
        ("governance_angular_gap", "float", "A", "Gap angle between radial segments in degrees", "type_specific.cycle_gap_angle", "Phase C"),
        ("governance_flow_direction", "str", "A", "Flow direction: clockwise, counterclockwise, left-to-right, top-to-bottom", "type_specific.cycle_flow_direction", "Phase C"),
        ("governance_centering_rule", "str", "A", "Cross-axis alignment: center_x, center_y, center_both, none", "canonical_geometry.centering_rule", "Phase C"),
        ("governance_spacing_mode", "str", "A", "Inter-stage spacing: overlap, uniform, proportional", "canonical_geometry.spacing_mode", "Phase C"),
        ("governance_overlap_ratio", "float", "A", "Overlap as fraction of stage size along progress axis", "canonical_geometry.overlap_ratio", "Phase C"),
        ("governance_rotation_rule", "str", "A", "How rotation varies per stage: tangential (follows angle), constant, alternating, incremental, none", "_detect_rotation_rule()", "Done"),
        ("governance_rotation_offset", "float", "A", "Base rotation offset in degrees (for tangential: rot = angle + offset)", "_detect_rotation_rule()", "Done"),
        ("governance_dual_orientation", "bool", "A", "Whether stages use two orientations (portrait at L/R, landscape at T/B in radial layouts)", "_compute_radial_targets()", "Done"),
        ("governance_portrait_card_size", "Dict", "A", "Portrait card dimensions {cx, cy} for dual-orientation radial layouts", "_compute_radial_targets()", "Done"),
        ("governance_landscape_card_size", "Dict", "A", "Landscape card dimensions {cx, cy} for dual-orientation radial layouts", "_compute_radial_targets()", "Done"),
        ("governance_companion_pattern", "str", "A", "Companion placement rule: alternating_lr, all_right, stacked, radial_outward", "desc.cross_axis_positions", "Phase E"),
        ("governance_decorative_anchoring", "str", "A", "How decoratives relate to stages: between, around, overlay", "Not in DB", "Phase E"),
        # ── Connector geometry (between stages) ──
        ("connector_endpoints", "List[Dict]", "A", "Connector line start/end positions as stage-relative ratios: [{from_stage, to_stage, from_anchor, to_anchor}]", "Not in DB", "Phase 11"),
        ("connector_line_type", "str", "A", "Connector routing: straight, elbow, curved", "Not in DB", "Phase 11"),
        ("connector_progression_rule", "str", "A", "How connectors scale with stage count: chain (1→2→3), hub (all from center), ring (circular)", "Not in DB", "Phase 11"),
        # ── Fill/color progression ──
        ("fill_progression_type", "str", "A", "How fill changes per stage: fixed, darkening, lightening, hue_shift, custom", "Not in DB", "Phase 11"),
        ("fill_color_sequence", "List[str]", "A", "Per-stage fill colors as hex values", "Not in DB", "Phase 11"),
        ("fill_darkening_ratio", "float", "A", "Per-stage color darkening ratio (e.g., 0.85 = 15% darker each stage)", "Not in DB", "Phase 11"),
        # ── Text progression ──
        ("text_size_sequence", "List[float]", "A", "Per-stage font sizes in points — captures lid vs body differences", "Not in DB", "Phase 11"),
        ("text_weight_sequence", "List[str]", "A", "Per-stage font weight: bold, regular, light", "Not in DB", "Phase 11"),
        # ── Effects progression ──
        ("shadow_properties", "Dict", "A", "Shadow settings: {offset_x, offset_y, blur, color, opacity}", "Not in DB", "Phase 11"),
        ("shadow_progression", "str", "A", "How shadow varies per stage: fixed, intensifying, none", "Not in DB", "Phase 11"),
        # ── Shape constraints ──
        ("aspect_ratio_locked", "bool", "A", "Whether shape has noChangeAspect lock — prevents distortion during resize", "Not in DB", "Phase 11"),
        ("adj_parameter_sequence", "List[List]", "A", "Per-stage adjustment handle values — captures progressive chevron depth etc.", "Not in DB", "Phase 11"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 38. TYPE-SPECIFIC: LIST / STACKED CARDS / VERTICAL BLOCKS
    # ══════════════════════════════════════════════════════════════════════════
    ("38. TYPE-SPECIFIC: LIST / STACKED CARDS", [
        ("list_block_count", "int", "A", "Number of stacked blocks/cards in the list", "Not in DB", "Phase 10"),
        ("list_per_block_bbox", "List[Dict]", "A", "Bounding box per block: [{x, y, cx, cy}]", "Not in DB", "Phase 10"),
        ("list_inter_block_spacing", "List[float]", "A", "Gap between consecutive blocks in EMU", "Not in DB", "Phase 10"),
        ("list_height_uniformity", "str", "A", "uniform or variable — whether all blocks have equal height", "Not in DB", "Phase 10"),
        ("list_corner_radii", "List[float]", "A", "Corner radius per block (0 = sharp corners)", "Not in DB", "Phase 10"),
        ("list_card_padding", "Dict", "A", "Internal padding within each card: {left, top, right, bottom} in EMU", "Not in DB", "Phase 10"),
        ("list_alignment_spine", "float", "A", "X-coordinate of the alignment spine (left edge, center, or custom)", "Not in DB", "Phase 10"),
        ("list_divider_positions", "List[float]", "A", "Y-positions of divider lines between blocks", "Not in DB", "Phase 10"),
        ("list_background_banding", "bool", "A", "Whether alternating background fills are used", "Not in DB", "Phase 10"),
        ("list_alternating_offsets", "List[float]", "A", "Left-right alternating X-offsets per block (0 if none)", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 39. TYPE-SPECIFIC: HORIZONTAL PROCESS / SEQUENTIAL BOXES
    # ══════════════════════════════════════════════════════════════════════════
    ("39. TYPE-SPECIFIC: HORIZONTAL PROCESS", [
        ("hproc_stage_count", "int", "A", "Number of sequential process stages", "Not in DB", "Phase 10"),
        ("hproc_stage_order", "List[int]", "A", "Left-to-right ordering of stages", "Not in DB", "Phase 10"),
        ("hproc_per_stage_bbox", "List[Dict]", "A", "Bounding box per stage: [{x, y, cx, cy}]", "Not in DB", "Phase 10"),
        ("hproc_step_widths", "List[float]", "A", "Width of each step in EMU", "Not in DB", "Phase 10"),
        ("hproc_step_heights", "List[float]", "A", "Height of each step in EMU", "Not in DB", "Phase 10"),
        ("hproc_inter_step_gap", "List[float]", "A", "Gap between consecutive steps in EMU", "Not in DB", "Phase 10"),
        ("hproc_separator_type", "str", "A", "Type of separator between steps: arrow, caret, line, gap, none", "Not in DB", "Phase 10"),
        ("hproc_baseline_y", "float", "A", "Central baseline Y-coordinate for vertical alignment", "Not in DB", "Phase 10"),
        ("hproc_progression_direction", "str", "A", "left_to_right or right_to_left", "Not in DB", "Phase 10"),
        ("hproc_connector_anchors", "List[Dict]", "A", "Connector attachment points between steps: [{from_step, to_step, x, y}]", "Not in DB", "Phase 10"),
        ("hproc_proportions_type", "str", "A", "repeated (equal widths) or variable (different widths per step)", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 40. TYPE-SPECIFIC: CHEVRON PROCESS
    # ══════════════════════════════════════════════════════════════════════════
    ("40. TYPE-SPECIFIC: CHEVRON PROCESS", [
        ("chevron_count", "int", "A", "Number of chevron shapes in the process", "Not in DB", "Phase 10"),
        ("chevron_head_angle", "float", "A", "Angle of the chevron point/head in degrees", "Not in DB", "Phase 10"),
        ("chevron_tail_angle", "float", "A", "Angle of the chevron tail notch in degrees", "Not in DB", "Phase 10"),
        ("chevron_notch_depth", "float", "A", "Depth of the tail notch in EMU", "Not in DB", "Phase 10"),
        ("chevron_overlap", "float", "A", "Overlap amount between adjacent chevrons in EMU", "Not in DB", "Phase 10"),
        ("chevron_shaft_length", "float", "A", "Length of the chevron body (excluding head) in EMU", "Not in DB", "Phase 10"),
        ("chevron_edge_symmetry", "bool", "A", "Whether top and bottom edges are symmetric", "Not in DB", "Phase 10"),
        ("chevron_seam_positions", "List[float]", "A", "X-positions where chevrons connect/overlap", "Not in DB", "Phase 10"),
        ("chevron_label_safe_area", "List[Dict]", "A", "Text-safe rectangle inside each chevron: [{x, y, cx, cy}]", "Not in DB", "Phase 10"),
        ("chevron_taper_consistency", "bool", "A", "Whether all chevrons have identical proportions or taper across stages", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 41. TYPE-SPECIFIC: ARROW PROCESS
    # ══════════════════════════════════════════════════════════════════════════
    ("41. TYPE-SPECIFIC: ARROW PROCESS", [
        ("arrow_body_length", "float", "A", "Arrow body length in EMU", "Not in DB", "Phase 10"),
        ("arrow_body_height", "float", "A", "Arrow body height in EMU", "Not in DB", "Phase 10"),
        ("arrow_head_width", "float", "A", "Arrowhead width in EMU", "Not in DB", "Phase 10"),
        ("arrow_head_length", "float", "A", "Arrowhead length in EMU", "Not in DB", "Phase 10"),
        ("arrow_shaft_thickness", "float", "A", "Shaft thickness in EMU", "Not in DB", "Phase 10"),
        ("arrow_notch_depth", "float", "A", "Tail notch depth in EMU", "Not in DB", "Phase 10"),
        ("arrow_direction", "str", "A", "Arrow direction: right, left, up, down, bidirectional", "Not in DB", "Phase 10"),
        ("arrow_multi_overlap", "float", "A", "Overlap between multi-arrow segments in EMU", "Not in DB", "Phase 10"),
        ("arrow_segment_boundaries", "List[float]", "A", "Boundary positions for segmented/stacked arrows", "Not in DB", "Phase 10"),
        ("arrow_head_style", "str", "A", "Arrowhead style: triangle, stealth, diamond, oval, open, none", "Not in DB", "Phase 10"),
        ("arrow_centerline", "Dict", "A", "Centerline start/end: {x1, y1, x2, y2}", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 42. TYPE-SPECIFIC: RIBBON / FOLDED PROCESS / BANNER
    # ══════════════════════════════════════════════════════════════════════════
    ("42. TYPE-SPECIFIC: RIBBON / BANNER", [
        ("ribbon_outline_path", "str", "R", "Main path outline of ribbon shape as serialized path commands", "Not in DB", "Phase 10"),
        ("ribbon_fold_lines", "List[Dict]", "A", "Fold line positions and angles: [{x, y, angle}]", "Not in DB", "Phase 10"),
        ("ribbon_fold_depth", "float", "A", "Depth of each fold in EMU", "Not in DB", "Phase 10"),
        ("ribbon_thickness", "float", "A", "Visual thickness of the ribbon band in EMU", "Not in DB", "Phase 10"),
        ("ribbon_front_back_faces", "List[Dict]", "R", "Polygon coordinates for front/back face regions", "Not in DB", "Phase 10"),
        ("ribbon_shadow_offset", "Dict", "A", "Shadow offset used for depth cue: {dx, dy} in EMU", "Not in DB", "Phase 10"),
        ("ribbon_tail_cut_angle", "float", "A", "Angle of the tail cut in degrees", "Not in DB", "Phase 10"),
        ("ribbon_curl_radius", "float", "A", "Curl radius at ribbon ends in EMU", "Not in DB", "Phase 10"),
        ("ribbon_overlap_order", "List[int]", "A", "Z-order stacking of overlapping ribbon segments", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 43. TYPE-SPECIFIC: TIMELINE (LINEAR)
    # ══════════════════════════════════════════════════════════════════════════
    ("43. TYPE-SPECIFIC: TIMELINE (LINEAR)", [
        ("timeline_axis_start", "Dict", "A", "Main axis line start point: {x, y} in EMU", "Not in DB", "Phase 10"),
        ("timeline_axis_end", "Dict", "A", "Main axis line end point: {x, y} in EMU", "Not in DB", "Phase 10"),
        ("timeline_orientation", "str", "A", "horizontal or vertical axis orientation", "Not in DB", "Phase 10"),
        ("timeline_scale_type", "str", "A", "even_spacing or proportional_time — how milestones are distributed", "Not in DB", "Phase 10"),
        ("timeline_milestone_positions", "List[float]", "A", "Position of each milestone along the axis (0.0-1.0 normalized)", "Not in DB", "Phase 10"),
        ("timeline_marker_shapes", "List[str]", "A", "Shape type at each milestone: circle, diamond, square, etc.", "Not in DB", "Phase 10"),
        ("timeline_marker_sizes", "List[float]", "A", "Size of each milestone marker in EMU", "Not in DB", "Phase 10"),
        ("timeline_callout_lengths", "List[float]", "A", "Leader line lengths from axis to callout boxes in EMU", "Not in DB", "Phase 10"),
        ("timeline_placement_pattern", "str", "A", "above, below, or alternating — where labels appear relative to axis", "Not in DB", "Phase 10"),
        ("timeline_label_offsets", "List[Dict]", "A", "Label box offset from milestone: [{dx, dy}] in EMU", "Not in DB", "Phase 10"),
        ("timeline_tick_spacing", "float", "A", "Interval tick spacing along axis in EMU", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 44. TYPE-SPECIFIC: TIMELINE (CURVED / SERPENTINE)
    # ══════════════════════════════════════════════════════════════════════════
    ("44. TYPE-SPECIFIC: TIMELINE (CURVED)", [
        ("curved_tl_spline_path", "str", "R", "Underlying spline/bezier path as serialized commands", "Not in DB", "Phase 10"),
        ("curved_tl_arc_lengths", "List[float]", "A", "Arc length between consecutive milestones along the path", "Not in DB", "Phase 10"),
        ("curved_tl_curvature", "List[float]", "A", "Curvature values at sampled points along the path", "Not in DB", "Phase 10"),
        ("curved_tl_milestone_anchors", "List[Dict]", "A", "Milestone positions on path: [{t, x, y}] where t is path parameter", "Not in DB", "Phase 10"),
        ("curved_tl_tangent_angles", "List[float]", "A", "Tangent angle at each milestone in degrees", "Not in DB", "Phase 10"),
        ("curved_tl_label_alternation", "str", "A", "Label alternation pattern: above_below, left_right, none", "Not in DB", "Phase 10"),
        ("curved_tl_turn_radii", "List[float]", "A", "Radius of each turn/bend in EMU", "Not in DB", "Phase 10"),
        ("curved_tl_direction_reversals", "List[int]", "A", "Indices where path direction reverses (serpentine turns)", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 45. TYPE-SPECIFIC: ROADMAP / GANTT-STYLE
    # ══════════════════════════════════════════════════════════════════════════
    ("45. TYPE-SPECIFIC: ROADMAP / GANTT", [
        ("gantt_lane_count", "int", "A", "Number of swimlanes/rows", "Not in DB", "Phase 10"),
        ("gantt_lane_heights", "List[float]", "A", "Height of each lane in EMU", "Not in DB", "Phase 10"),
        ("gantt_lane_y_positions", "List[float]", "A", "Y-position of each lane top edge", "Not in DB", "Phase 10"),
        ("gantt_phase_boundaries", "List[Dict]", "A", "Phase band boundaries: [{x_start, x_end, label}]", "Not in DB", "Phase 10"),
        ("gantt_bar_positions", "List[Dict]", "A", "Activity bars: [{lane, x_start, x_end, y, height}]", "Not in DB", "Phase 10"),
        ("gantt_milestone_symbols", "List[Dict]", "A", "Milestone markers: [{lane, x, symbol_type}]", "Not in DB", "Phase 10"),
        ("gantt_dependency_connectors", "List[Dict]", "A", "Dependency arrows: [{from_bar, to_bar, path_points}]", "Not in DB", "Phase 10"),
        ("gantt_grid_spacing", "Dict", "A", "Time grid: {unit: month/quarter/week, spacing_emu, label_positions}", "Not in DB", "Phase 10"),
        ("gantt_overlap_logic", "str", "A", "How overlapping activities display: stacked, overlapping, offset", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 46. TYPE-SPECIFIC: STEP / STAIRCASE / LADDER
    # ══════════════════════════════════════════════════════════════════════════
    ("46. TYPE-SPECIFIC: STEP / STAIRCASE", [
        ("stair_step_count", "int", "A", "Number of steps in the staircase", "Not in DB", "Phase 10"),
        ("stair_riser_height", "float", "A", "Vertical rise per step in EMU", "Not in DB", "Phase 10"),
        ("stair_tread_width", "float", "A", "Horizontal depth per step in EMU", "Not in DB", "Phase 10"),
        ("stair_slope_direction", "str", "A", "ascending_right, ascending_left, descending_right, descending_left", "Not in DB", "Phase 10"),
        ("stair_cumulative_profile", "List[Dict]", "A", "Cumulative step positions: [{x, y}] defining the stair outline", "Not in DB", "Phase 10"),
        ("stair_dimension_uniformity", "str", "A", "equal or variable — whether all steps are same size", "Not in DB", "Phase 10"),
        ("stair_outline_path", "str", "R", "Complete stair outline path as serialized commands", "Not in DB", "Phase 10"),
        ("stair_label_anchors", "List[Dict]", "A", "Label-safe area per step: [{x, y, cx, cy}]", "Not in DB", "Phase 10"),
        ("stair_connector_positions", "List[Dict]", "A", "Handrail/connector line positions if present", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 47. TYPE-SPECIFIC: FUNNEL (CLASSIC TRAPEZOID STACK)
    # ══════════════════════════════════════════════════════════════════════════
    ("47. TYPE-SPECIFIC: FUNNEL", [
        ("funnel_overall_height", "float", "A", "Total funnel height in EMU", "Not in DB", "Phase 10"),
        ("funnel_top_width", "float", "A", "Width at the top (widest point) in EMU", "Not in DB", "Phase 10"),
        ("funnel_bottom_width", "float", "A", "Width at the bottom (narrowest point) in EMU", "Not in DB", "Phase 10"),
        ("funnel_center_spine_x", "float", "A", "X-coordinate of the funnel center spine", "Not in DB", "Phase 10"),
        ("funnel_left_wall_angle", "float", "A", "Left wall angle from vertical in degrees — defines the taper silhouette", "Not in DB", "Phase 10"),
        ("funnel_right_wall_angle", "float", "A", "Right wall angle from vertical in degrees", "Not in DB", "Phase 10"),
        ("funnel_per_stage_top_width", "List[float]", "A", "Top width of each stage in EMU — captures the actual visual taper curve", "Not in DB", "Phase 10"),
        ("funnel_per_stage_bottom_width", "List[float]", "A", "Bottom width of each stage in EMU", "Not in DB", "Phase 10"),
        ("funnel_per_stage_height", "List[float]", "A", "Height of each stage in EMU", "Not in DB", "Phase 10"),
        ("funnel_boundary_y_positions", "List[float]", "A", "Y-positions of stage boundaries (where one stage ends and next begins)", "Not in DB", "Phase 10"),
        ("funnel_symmetry", "bool", "A", "Whether left and right walls are symmetric", "Not in DB", "Phase 10"),
        ("funnel_neck_width", "float", "A", "Width of neck/outlet if present (narrow bottom) in EMU", "Not in DB", "Phase 10"),
        ("funnel_cap_geometry", "Dict", "R", "Top cap shape geometry (rounded top, flat, etc.)", "Not in DB", "Phase 10"),
        ("funnel_base_geometry", "Dict", "R", "Base shape geometry (flat, pointed, rounded)", "Not in DB", "Phase 10"),
        ("funnel_wall_curvature", "str", "A", "straight or curved — whether walls follow linear or curved path", "Not in DB", "Phase 10"),
        ("funnel_separator_style", "str", "A", "Style of lines between stages: solid, dashed, none, gap", "Not in DB", "Phase 10"),
        ("funnel_3d_side_faces", "List[Dict]", "R", "3D side-face polygon coordinates if present", "Not in DB", "Phase 10"),
        ("funnel_visual_taper_ratios", "List[float]", "A", "Actual visual width ratios of structural core per stage (not bbox) — the taper angle the eye sees", "Not in DB", "Phase 10"),
        ("funnel_is_inverted", "bool", "A", "Whether funnel is inverted (narrow at top, wide at bottom)", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 48. TYPE-SPECIFIC: FRUSTUM / CONE / TAPERED CYLINDER
    # ══════════════════════════════════════════════════════════════════════════
    ("48. TYPE-SPECIFIC: FRUSTUM / CONE", [
        ("frustum_top_width", "float", "A", "Top ellipse or edge width in EMU", "Not in DB", "Phase 10"),
        ("frustum_bottom_width", "float", "A", "Bottom ellipse or edge width in EMU", "Not in DB", "Phase 10"),
        ("frustum_taper_angle", "float", "A", "Taper angle from vertical in degrees", "Not in DB", "Phase 10"),
        ("frustum_front_arc_depth", "float", "A", "Depth of front arc curve in EMU (3D illusion)", "Not in DB", "Phase 10"),
        ("frustum_rear_arc_depth", "float", "A", "Depth of rear arc curve in EMU", "Not in DB", "Phase 10"),
        ("frustum_horizon_line_y", "float", "A", "Y-position of visible horizon line", "Not in DB", "Phase 10"),
        ("frustum_segment_curves", "List[Dict]", "R", "Curve coordinates for segment split lines between tiers", "Not in DB", "Phase 10"),
        ("frustum_wall_curvature", "float", "A", "Wall curvature radius (0 = straight, >0 = convex/concave)", "Not in DB", "Phase 10"),
        ("frustum_3d_faces", "List[Dict]", "R", "3D extrusion illusion face polygons", "Not in DB", "Phase 10"),
        ("frustum_highlight_boundaries", "List[Dict]", "R", "Highlight and shadow boundary shapes for 3D effect", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 49. TYPE-SPECIFIC: PYRAMID (SEGMENTED)
    # ══════════════════════════════════════════════════════════════════════════
    ("49. TYPE-SPECIFIC: PYRAMID", [
        ("pyramid_base_width", "float", "A", "Width at the base (widest point) in EMU", "Not in DB", "Phase 10"),
        ("pyramid_apex_point", "Dict", "A", "Apex coordinates: {x, y} in EMU", "Not in DB", "Phase 10"),
        ("pyramid_left_edge_angle", "float", "A", "Left edge angle from vertical in degrees", "Not in DB", "Phase 10"),
        ("pyramid_right_edge_angle", "float", "A", "Right edge angle from vertical in degrees", "Not in DB", "Phase 10"),
        ("pyramid_tier_count", "int", "A", "Number of horizontal tiers/segments", "Not in DB", "Phase 10"),
        ("pyramid_tier_boundary_y", "List[float]", "A", "Y-positions of tier boundaries from apex to base", "Not in DB", "Phase 10"),
        ("pyramid_tier_widths", "List[float]", "A", "Width at each tier boundary in EMU", "Not in DB", "Phase 10"),
        ("pyramid_apex_centered", "bool", "A", "Whether apex is centered (symmetric) or offset", "Not in DB", "Phase 10"),
        ("pyramid_symmetry", "bool", "A", "Whether left and right edges are symmetric", "Not in DB", "Phase 10"),
        ("pyramid_separator_thickness", "float", "A", "Thickness of separator lines between tiers in EMU", "Not in DB", "Phase 10"),
        ("pyramid_3d_side_faces", "List[Dict]", "R", "3D side-face polygon coordinates for 3D pyramids", "Not in DB", "Phase 10"),
        ("pyramid_label_safe_regions", "List[Dict]", "A", "Text-safe area per tier: [{x, y, cx, cy}]", "Not in DB", "Phase 10"),
        ("pyramid_is_inverted", "bool", "A", "Whether pyramid is inverted (apex at bottom)", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 50. TYPE-SPECIFIC: TRIANGLE / WEDGE / SUMMIT
    # ══════════════════════════════════════════════════════════════════════════
    ("50. TYPE-SPECIFIC: TRIANGLE / WEDGE", [
        ("triangle_corners", "List[Dict]", "A", "Three corner coordinates: [{x, y}] in EMU", "Not in DB", "Phase 10"),
        ("triangle_apex_angle", "float", "A", "Angle at the apex vertex in degrees", "Not in DB", "Phase 10"),
        ("triangle_base_width", "float", "A", "Width of the base edge in EMU", "Not in DB", "Phase 10"),
        ("triangle_internal_splits", "List[Dict]", "A", "Internal split lines: [{type: horizontal/radial, position}]", "Not in DB", "Phase 10"),
        ("triangle_wedge_angles", "List[float]", "A", "Angle of each wedge segment in degrees", "Not in DB", "Phase 10"),
        ("triangle_center_of_mass", "Dict", "A", "Centroid position: {x, y} in EMU", "Not in DB", "Phase 10"),
        ("triangle_text_safe_area", "Dict", "A", "Largest inscribed text-safe rectangle: {x, y, cx, cy}", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 51. TYPE-SPECIFIC: HOURGLASS / BOW-TIE / DOUBLE FUNNEL
    # ══════════════════════════════════════════════════════════════════════════
    ("51. TYPE-SPECIFIC: HOURGLASS / BOW-TIE", [
        ("hourglass_left_geometry", "Dict", "R", "Left cone/funnel geometry: {top_width, bottom_width, height, wall_angles}", "Not in DB", "Phase 10"),
        ("hourglass_right_geometry", "Dict", "R", "Right cone/funnel geometry: {top_width, bottom_width, height, wall_angles}", "Not in DB", "Phase 10"),
        ("hourglass_waist_position", "Dict", "A", "Waist/neck position: {x, y} in EMU", "Not in DB", "Phase 10"),
        ("hourglass_waist_width", "float", "A", "Width at the waist/neck in EMU", "Not in DB", "Phase 10"),
        ("hourglass_waist_symmetry", "bool", "A", "Whether the two halves are symmetric across the waist", "Not in DB", "Phase 10"),
        ("hourglass_crossing_angle", "float", "A", "Angle at the neck crossing point in degrees", "Not in DB", "Phase 10"),
        ("hourglass_per_side_stages", "List[Dict]", "A", "Stage segmentation on each side: [{side, stage_idx, top_w, bottom_w, height}]", "Not in DB", "Phase 10"),
        ("hourglass_taper_symmetry", "str", "A", "mirrored or asymmetric — taper behavior across the two halves", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 52. TYPE-SPECIFIC: CYCLE (CIRCULAR ARROWS)
    # ══════════════════════════════════════════════════════════════════════════
    ("52. TYPE-SPECIFIC: CYCLE (CIRCULAR ARROWS)", [
        ("cycle_outer_radius", "float", "A", "Outer radius of the cycle ring in EMU", "Not in DB", "Phase 10"),
        ("cycle_inner_radius", "float", "A", "Inner radius of the cycle ring in EMU", "Not in DB", "Phase 10"),
        ("cycle_ring_thickness", "float", "A", "Ring thickness (outer - inner) in EMU", "Not in DB", "Phase 10"),
        ("cycle_start_angle", "float", "A", "Start angle of the first segment in degrees (0 = 3 o'clock)", "Not in DB", "Phase 10"),
        ("cycle_segment_count", "int", "A", "Number of arc segments in the cycle", "Not in DB", "Phase 10"),
        ("cycle_per_segment_sweep", "List[float]", "A", "Sweep angle per segment in degrees", "Not in DB", "Phase 10"),
        ("cycle_gap_angle", "float", "A", "Gap angle between segments in degrees", "Not in DB", "Phase 10"),
        ("cycle_arrowhead_geometry", "List[Dict]", "R", "Arrowhead shapes embedded in ring: [{segment, path, direction}]", "Not in DB", "Phase 10"),
        ("cycle_flow_direction", "str", "A", "clockwise or counterclockwise", "Not in DB", "Phase 10"),
        ("cycle_hub_size", "float", "A", "Central hub radius in EMU (0 if no hub)", "Not in DB", "Phase 10"),
        ("cycle_label_anchor_angles", "List[float]", "A", "Angle at which each segment's label is anchored", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 53. TYPE-SPECIFIC: DONUT / RING / SEGMENTED RING
    # ══════════════════════════════════════════════════════════════════════════
    ("53. TYPE-SPECIFIC: DONUT / RING", [
        ("donut_outer_radius", "float", "A", "Outer radius in EMU", "Not in DB", "Phase 10"),
        ("donut_inner_radius", "float", "A", "Inner radius (hole size) in EMU", "Not in DB", "Phase 10"),
        ("donut_ring_thickness", "float", "A", "Ring thickness in EMU", "Not in DB", "Phase 10"),
        ("donut_segment_sweeps", "List[float]", "A", "Sweep angle per segment in degrees", "Not in DB", "Phase 10"),
        ("donut_gap_spacing", "float", "A", "Gap between segments in degrees", "Not in DB", "Phase 10"),
        ("donut_nested_ring_count", "int", "A", "Number of concentric rings (1 = single donut)", "Not in DB", "Phase 10"),
        ("donut_concentric_alignment", "bool", "A", "Whether nested rings share the same center", "Not in DB", "Phase 10"),
        ("donut_radial_dividers", "List[float]", "A", "Angles of radial divider lines in degrees", "Not in DB", "Phase 10"),
        ("donut_label_leader_angles", "List[float]", "A", "Callout leader line angles for each segment", "Not in DB", "Phase 10"),
        ("donut_center_hole_size", "float", "A", "Center hole diameter in EMU", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 54. TYPE-SPECIFIC: PIE / WEDGE / POLAR SEGMENTS
    # ══════════════════════════════════════════════════════════════════════════
    ("54. TYPE-SPECIFIC: PIE / WEDGE", [
        ("pie_center", "Dict", "A", "Center point: {x, y} in EMU", "Not in DB", "Phase 10"),
        ("pie_radius", "float", "A", "Radius of the pie in EMU", "Not in DB", "Phase 10"),
        ("pie_per_wedge_angles", "List[Dict]", "A", "Start/end angle per wedge: [{start, end}] in degrees", "Not in DB", "Phase 10"),
        ("pie_inner_radius", "float", "A", "Inner radius if partial donut (0 = full pie)", "Not in DB", "Phase 10"),
        ("pie_wedge_ordering", "List[int]", "A", "Clockwise ordering of wedges", "Not in DB", "Phase 10"),
        ("pie_explode_offsets", "List[float]", "A", "Explode distance per wedge in EMU (0 = not exploded)", "Not in DB", "Phase 10"),
        ("pie_proportional_vs_equal", "str", "A", "percent_proportional or equal_sectors — sizing method", "Not in DB", "Phase 10"),
        ("pie_label_radial_lines", "List[Dict]", "A", "Radial label leader lines: [{wedge, inner_r, outer_r, angle}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 55. TYPE-SPECIFIC: RADIAL HUB-AND-SPOKE
    # ══════════════════════════════════════════════════════════════════════════
    ("55. TYPE-SPECIFIC: RADIAL HUB-AND-SPOKE", [
        ("radial_hub_center", "Dict", "A", "Hub center: {x, y} in EMU", "Not in DB", "Phase 10"),
        ("radial_hub_radius", "float", "A", "Hub radius in EMU", "Not in DB", "Phase 10"),
        ("radial_spoke_count", "int", "A", "Number of spokes radiating from hub", "Not in DB", "Phase 10"),
        ("radial_spoke_angles", "List[float]", "A", "Angle of each spoke in degrees", "Not in DB", "Phase 10"),
        ("radial_spoke_lengths", "List[float]", "A", "Length of each spoke in EMU", "Not in DB", "Phase 10"),
        ("radial_spoke_thickness", "float", "A", "Spoke line thickness in EMU", "Not in DB", "Phase 10"),
        ("radial_node_sizes", "List[float]", "A", "Size of node at each spoke endpoint in EMU", "Not in DB", "Phase 10"),
        ("radial_angle_distribution", "str", "A", "equal_angle or custom_angle — how spokes are distributed", "Not in DB", "Phase 10"),
        ("radial_ring_anchors", "List[float]", "A", "Radii of concentric ring anchors if present", "Not in DB", "Phase 10"),
        ("radial_branch_depth", "List[int]", "A", "Hierarchy depth from each spoke (1 = no sub-branches)", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 56. TYPE-SPECIFIC: WHEEL / ORBIT / CONCENTRIC
    # ══════════════════════════════════════════════════════════════════════════
    ("56. TYPE-SPECIFIC: WHEEL / ORBIT", [
        ("orbit_ring_count", "int", "A", "Number of concentric orbital rings", "Not in DB", "Phase 10"),
        ("orbit_ring_radii", "List[float]", "A", "Radius of each orbital ring in EMU", "Not in DB", "Phase 10"),
        ("orbit_node_angular_positions", "List[List[float]]", "A", "Angular positions of nodes per ring: [[angles_ring_0], [angles_ring_1], ...]", "Not in DB", "Phase 10"),
        ("orbit_node_ring_attachment", "List[Dict]", "A", "Which ring each node sits on: [{node_id, ring_idx, angle}]", "Not in DB", "Phase 10"),
        ("orbit_center_to_node_connectors", "List[Dict]", "A", "Connector paths from center to nodes: [{node_id, path}]", "Not in DB", "Phase 10"),
        ("orbit_satellite_spacing", "str", "A", "equal_angle, packed, or custom — how satellites are distributed per ring", "Not in DB", "Phase 10"),
        ("orbit_collision_offsets", "List[Dict]", "A", "Collision-avoidance offsets for overlapping nodes: [{node_id, dx, dy}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 57. TYPE-SPECIFIC: TARGET / BULLSEYE
    # ══════════════════════════════════════════════════════════════════════════
    ("57. TYPE-SPECIFIC: TARGET / BULLSEYE", [
        ("target_ring_count", "int", "A", "Number of concentric rings", "Not in DB", "Phase 10"),
        ("target_ring_radii", "List[float]", "A", "Radius of each ring in EMU (inner to outer)", "Not in DB", "Phase 10"),
        ("target_center", "Dict", "A", "Center point: {x, y} in EMU", "Not in DB", "Phase 10"),
        ("target_ring_thickness_uniformity", "str", "A", "equal or variable — whether rings have same thickness", "Not in DB", "Phase 10"),
        ("target_quadrant_overlays", "List[Dict]", "A", "Quadrant overlay lines/fills if present", "Not in DB", "Phase 10"),
        ("target_callout_anchors", "List[Dict]", "A", "Callout leader anchors per ring: [{ring_idx, angle, length}]", "Not in DB", "Phase 10"),
        ("target_marker_positions", "List[Dict]", "A", "Marker/pin positions: [{ring_idx, angle, offset}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 58. TYPE-SPECIFIC: VENN / EULER OVERLAP
    # ══════════════════════════════════════════════════════════════════════════
    ("58. TYPE-SPECIFIC: VENN / EULER", [
        ("venn_circle_centers", "List[Dict]", "A", "Center of each circle/ellipse: [{x, y}] in EMU", "Not in DB", "Phase 10"),
        ("venn_radii_x", "List[float]", "A", "X-radius of each circle/ellipse in EMU", "Not in DB", "Phase 10"),
        ("venn_radii_y", "List[float]", "A", "Y-radius of each circle/ellipse in EMU", "Not in DB", "Phase 10"),
        ("venn_rotation", "List[float]", "A", "Rotation per ellipse in degrees", "Not in DB", "Phase 10"),
        ("venn_overlap_regions", "List[Dict]", "R", "Overlap area geometry: [{circles_involved, area_path}]", "Not in DB", "Phase 10"),
        ("venn_region_adjacency", "List[Dict]", "A", "Region adjacency graph: [{region_a, region_b, shared_boundary}]", "Not in DB", "Phase 10"),
        ("venn_label_anchors", "List[Dict]", "A", "Label anchor for each unique overlap region: [{region_id, x, y}]", "Not in DB", "Phase 10"),
        ("venn_intersection_contours", "List[str]", "R", "Exact intersection contour paths for non-circular shapes", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 59. TYPE-SPECIFIC: PETAL / FLOWER / ROSETTE
    # ══════════════════════════════════════════════════════════════════════════
    ("59. TYPE-SPECIFIC: PETAL / FLOWER", [
        ("petal_hub_size", "float", "A", "Center hub radius in EMU", "Not in DB", "Phase 10"),
        ("petal_count", "int", "A", "Number of petals", "Not in DB", "Phase 10"),
        ("petal_angle_spacing", "float", "A", "Angular spacing between petals in degrees", "Not in DB", "Phase 10"),
        ("petal_width", "float", "A", "Width of each petal in EMU", "Not in DB", "Phase 10"),
        ("petal_height", "float", "A", "Height/length of each petal in EMU", "Not in DB", "Phase 10"),
        ("petal_rotation_per", "float", "A", "Rotation applied to each successive petal in degrees", "Not in DB", "Phase 10"),
        ("petal_overlap", "float", "A", "Overlap between adjacent petals in EMU", "Not in DB", "Phase 10"),
        ("petal_inner_outer_radius", "Dict", "A", "Inner and outer extent of petal tips: {inner, outer} in EMU", "Not in DB", "Phase 10"),
        ("petal_symmetry_order", "int", "A", "Rotational symmetry order (e.g., 5 for 5-fold symmetry)", "Not in DB", "Phase 10"),
        ("petal_label_safe_area", "List[Dict]", "A", "Text-safe area per petal: [{x, y, cx, cy}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 60. TYPE-SPECIFIC: MATRIX (2x2, 3x3, NxM)
    # ══════════════════════════════════════════════════════════════════════════
    ("60. TYPE-SPECIFIC: MATRIX", [
        ("matrix_outer_bbox", "Dict", "A", "Overall matrix bounding box: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("matrix_row_count", "int", "A", "Number of rows", "Not in DB", "Phase 10"),
        ("matrix_col_count", "int", "A", "Number of columns", "Not in DB", "Phase 10"),
        ("matrix_row_heights", "List[float]", "A", "Height of each row in EMU", "Not in DB", "Phase 10"),
        ("matrix_col_widths", "List[float]", "A", "Width of each column in EMU", "Not in DB", "Phase 10"),
        ("matrix_gutter_width", "float", "A", "Gap between cells in EMU", "Not in DB", "Phase 10"),
        ("matrix_cell_bboxes", "List[List[Dict]]", "A", "Per-cell bounding box: [[{x,y,cx,cy}...] per row]", "Not in DB", "Phase 10"),
        ("matrix_central_axes", "Dict", "A", "Central axis positions: {x_axis_y, y_axis_x}", "Not in DB", "Phase 10"),
        ("matrix_headers", "Dict", "A", "Header positions: {row_headers, col_headers, corner}", "Not in DB", "Phase 10"),
        ("matrix_cell_uniformity", "str", "A", "equal or variable — whether all cells are same size", "Not in DB", "Phase 10"),
        ("matrix_merge_spans", "List[Dict]", "A", "Merged cell spans: [{row, col, row_span, col_span}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 61. TYPE-SPECIFIC: QUADRANT / PERCEPTUAL MAP
    # ══════════════════════════════════════════════════════════════════════════
    ("61. TYPE-SPECIFIC: QUADRANT / MAP", [
        ("quadrant_x_axis", "Dict", "A", "X-axis: {start_x, end_x, y, arrow_start, arrow_end}", "Not in DB", "Phase 10"),
        ("quadrant_y_axis", "Dict", "A", "Y-axis: {start_y, end_y, x, arrow_start, arrow_end}", "Not in DB", "Phase 10"),
        ("quadrant_boundaries", "Dict", "A", "Quadrant boundary positions: {x_intercept, y_intercept}", "Not in DB", "Phase 10"),
        ("quadrant_axis_labels", "List[Dict]", "A", "Axis label positions: [{axis, text, x, y}]", "Not in DB", "Phase 10"),
        ("quadrant_plot_points", "List[Dict]", "A", "Data point positions: [{x, y, label, radius}]", "Not in DB", "Phase 10"),
        ("quadrant_background_bands", "List[Dict]", "A", "Background band fills per quadrant", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 62. TYPE-SPECIFIC: GRID / HEATMAP / SCORECARD
    # ══════════════════════════════════════════════════════════════════════════
    ("62. TYPE-SPECIFIC: GRID / HEATMAP", [
        ("grid_dimensions", "Dict", "A", "Grid size: {rows, cols}", "Not in DB", "Phase 10"),
        ("grid_cell_positions", "List[List[Dict]]", "A", "Per-cell position: [[{x,y,cx,cy}...] per row]", "Not in DB", "Phase 10"),
        ("grid_row_col_bands", "List[Dict]", "A", "Alternating row/column band fills", "Not in DB", "Phase 10"),
        ("grid_merged_cells", "List[Dict]", "A", "Merged cell spans: [{row, col, row_span, col_span}]", "Not in DB", "Phase 10"),
        ("grid_label_columns", "List[int]", "A", "Column indices that serve as labels (not data)", "Not in DB", "Phase 10"),
        ("grid_icon_placement", "List[Dict]", "A", "Icon placement cells: [{row, col, icon_type}]", "Not in DB", "Phase 10"),
        ("grid_conditional_markers", "List[Dict]", "A", "Conditional formatting markers: [{row, col, marker_type, color}]", "Not in DB", "Phase 10"),
        ("grid_cell_padding", "Dict", "A", "Internal padding per cell: {left, top, right, bottom}", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 63. TYPE-SPECIFIC: HIERARCHY / ORG CHART / TREE
    # ══════════════════════════════════════════════════════════════════════════
    ("63. TYPE-SPECIFIC: HIERARCHY / ORG CHART", [
        ("tree_node_bboxes", "List[Dict]", "A", "Node bounding box per level: [{level, idx, x, y, cx, cy}]", "Not in DB", "Phase 10"),
        ("tree_depth", "int", "A", "Maximum depth of the tree hierarchy", "Not in DB", "Phase 10"),
        ("tree_parent_child_links", "List[Dict]", "A", "Parent-child relationships: [{parent_id, child_id}]", "Not in DB", "Phase 10"),
        ("tree_sibling_spacing", "float", "A", "Horizontal spacing between sibling nodes in EMU", "Not in DB", "Phase 10"),
        ("tree_branch_routing", "str", "A", "Connector routing: straight, elbow, curved", "Not in DB", "Phase 10"),
        ("tree_assistant_offsets", "List[Dict]", "A", "Assistant-node offset positions from manager: [{node_id, dx, dy}]", "Not in DB", "Phase 10"),
        ("tree_layout_type", "str", "A", "hanging, centered, left_aligned, right_aligned", "Not in DB", "Phase 10"),
        ("tree_connector_elbows", "List[Dict]", "R", "Connector elbow/bend coordinates: [{from_node, to_node, points}]", "Not in DB", "Phase 10"),
        ("tree_subtree_bboxes", "List[Dict]", "A", "Bounding box of each subtree: [{root_id, x, y, cx, cy}]", "Not in DB", "Phase 10"),
        ("tree_node_sibling_order", "List[Dict]", "A", "Order of siblings at each level: [{parent_id, ordered_children}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 64. TYPE-SPECIFIC: DECISION TREE / BRANCHING FLOW
    # ══════════════════════════════════════════════════════════════════════════
    ("64. TYPE-SPECIFIC: DECISION TREE", [
        ("dtree_root_node", "Dict", "A", "Root node bbox and shape: {x, y, cx, cy, shape_type}", "Not in DB", "Phase 10"),
        ("dtree_branch_splits", "List[Dict]", "A", "Branch split coordinates: [{parent_id, split_x, split_y, children}]", "Not in DB", "Phase 10"),
        ("dtree_branch_order", "List[Dict]", "A", "Left-to-right ordering of branches at each split", "Not in DB", "Phase 10"),
        ("dtree_label_anchors", "List[Dict]", "A", "Yes/no label positions on branches: [{branch, x, y, label}]", "Not in DB", "Phase 10"),
        ("dtree_branch_angles", "List[float]", "A", "Angle of each branch from parent in degrees", "Not in DB", "Phase 10"),
        ("dtree_connector_paths", "List[Dict]", "R", "Connector path control points: [{from_node, to_node, control_points}]", "Not in DB", "Phase 10"),
        ("dtree_terminal_geometry", "List[Dict]", "A", "Terminal/leaf node shapes: [{node_id, shape_type, bbox}]", "Not in DB", "Phase 10"),
        ("dtree_parallel_spacing", "float", "A", "Spacing between parallel branches in EMU", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 65. TYPE-SPECIFIC: FLOWCHART / PROCESS NETWORK
    # ══════════════════════════════════════════════════════════════════════════
    ("65. TYPE-SPECIFIC: FLOWCHART", [
        ("flow_node_symbols", "List[Dict]", "A", "Node type per shape: [{node_id, symbol: process/decision/terminator/io/...}]", "Not in DB", "Phase 10"),
        ("flow_connector_routes", "List[Dict]", "R", "Connector routing paths: [{from_id, to_id, waypoints, direction}]", "Not in DB", "Phase 10"),
        ("flow_entry_exit_anchors", "List[Dict]", "A", "Entry/exit anchor points per node: [{node_id, entry_side, exit_side}]", "Not in DB", "Phase 10"),
        ("flow_directionality", "str", "A", "top_to_bottom, left_to_right, or mixed", "Not in DB", "Phase 10"),
        ("flow_loopback_paths", "List[Dict]", "R", "Loopback connector paths: [{from_id, to_id, loop_path}]", "Not in DB", "Phase 10"),
        ("flow_branch_merge_points", "List[Dict]", "A", "Branch/merge junction positions: [{type, x, y, connected_nodes}]", "Not in DB", "Phase 10"),
        ("flow_swimlane_assignment", "List[Dict]", "A", "Node-to-swimlane mapping: [{node_id, lane_idx}]", "Not in DB", "Phase 10"),
        ("flow_routing_type", "str", "A", "orthogonal or freeform — connector routing style", "Not in DB", "Phase 10"),
        ("flow_junction_nodes", "List[Dict]", "A", "Junction/merge node positions: [{x, y, type}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 66. TYPE-SPECIFIC: SWIMLANE DIAGRAM
    # ══════════════════════════════════════════════════════════════════════════
    ("66. TYPE-SPECIFIC: SWIMLANE", [
        ("swimlane_count", "int", "A", "Number of swimlanes", "Not in DB", "Phase 10"),
        ("swimlane_boundaries", "List[Dict]", "A", "Lane boundary positions: [{y_top, y_bottom}] or [{x_left, x_right}]", "Not in DB", "Phase 10"),
        ("swimlane_labels", "List[Dict]", "A", "Lane labels: [{lane_idx, text, bbox}]", "Not in DB", "Phase 10"),
        ("swimlane_header_width", "float", "A", "Width of lane header column in EMU", "Not in DB", "Phase 10"),
        ("swimlane_node_assignment", "List[Dict]", "A", "Node-to-lane mapping: [{node_id, lane_idx}]", "Not in DB", "Phase 10"),
        ("swimlane_cross_connectors", "List[Dict]", "R", "Cross-lane connector paths: [{from_lane, to_lane, path}]", "Not in DB", "Phase 10"),
        ("swimlane_node_order", "List[Dict]", "A", "Process node order within each lane: [{lane_idx, ordered_nodes}]", "Not in DB", "Phase 10"),
        ("swimlane_separator_thickness", "float", "A", "Separator line thickness between lanes in EMU", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 67. TYPE-SPECIFIC: SANKEY / ALLUVIAL / FLOW VOLUME
    # ══════════════════════════════════════════════════════════════════════════
    ("67. TYPE-SPECIFIC: SANKEY / ALLUVIAL", [
        ("sankey_node_positions", "List[Dict]", "A", "Node positions and sizes: [{node_id, x, y, height}]", "Not in DB", "Phase 10"),
        ("sankey_node_heights", "List[float]", "A", "Node heights proportional to flow volume in EMU", "Not in DB", "Phase 10"),
        ("sankey_link_thickness_source", "List[float]", "A", "Link thickness at source end in EMU", "Not in DB", "Phase 10"),
        ("sankey_link_thickness_target", "List[float]", "A", "Link thickness at target end in EMU", "Not in DB", "Phase 10"),
        ("sankey_link_bezier_controls", "List[Dict]", "R", "Bezier control points for each link: [{from_id, to_id, cp1, cp2}]", "Not in DB", "Phase 10"),
        ("sankey_link_stacking_order", "List[int]", "A", "Z-order stacking of overlapping links", "Not in DB", "Phase 10"),
        ("sankey_split_merge_ratios", "List[Dict]", "A", "Split/merge ratios at nodes: [{node_id, in_ratios, out_ratios}]", "Not in DB", "Phase 10"),
        ("sankey_ribbon_gap", "float", "A", "Gap between adjacent ribbons at a node in EMU", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 68. TYPE-SPECIFIC: NETWORK / CONSTELLATION / GRAPH
    # ══════════════════════════════════════════════════════════════════════════
    ("68. TYPE-SPECIFIC: NETWORK / GRAPH", [
        ("network_node_positions", "List[Dict]", "A", "Node positions: [{node_id, x, y}]", "Not in DB", "Phase 10"),
        ("network_node_sizes", "List[float]", "A", "Node sizes in EMU (radius or side length)", "Not in DB", "Phase 10"),
        ("network_node_clusters", "List[Dict]", "A", "Cluster assignments: [{node_id, cluster_id}]", "Not in DB", "Phase 10"),
        ("network_edges", "List[Dict]", "A", "Edge list: [{from_id, to_id, weight, directed}]", "Not in DB", "Phase 10"),
        ("network_edge_routing", "List[Dict]", "R", "Edge routing paths: [{from_id, to_id, waypoints}]", "Not in DB", "Phase 10"),
        ("network_edge_weights_visual", "List[float]", "A", "Visual edge thickness (weight encoding) in EMU", "Not in DB", "Phase 10"),
        ("network_cluster_hulls", "List[Dict]", "R", "Cluster boundary hull paths: [{cluster_id, hull_path}]", "Not in DB", "Phase 10"),
        ("network_layout_type", "str", "A", "radial, force_directed, hierarchical, circular, or manual", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 69. TYPE-SPECIFIC: FISHBONE / ISHIKAWA
    # ══════════════════════════════════════════════════════════════════════════
    ("69. TYPE-SPECIFIC: FISHBONE / ISHIKAWA", [
        ("fishbone_spine_path", "Dict", "R", "Main spine path: {start, end, waypoints}", "Not in DB", "Phase 10"),
        ("fishbone_head_shape", "Dict", "R", "Head shape geometry at the effect end", "Not in DB", "Phase 10"),
        ("fishbone_rib_count", "int", "A", "Number of ribs (cause branches)", "Not in DB", "Phase 10"),
        ("fishbone_rib_angles", "List[float]", "A", "Angle of each rib from spine in degrees", "Not in DB", "Phase 10"),
        ("fishbone_rib_lengths", "List[float]", "A", "Length of each rib in EMU", "Not in DB", "Phase 10"),
        ("fishbone_side_alternation", "str", "A", "Alternation pattern of ribs: above_below, same_side", "Not in DB", "Phase 10"),
        ("fishbone_sub_rib_anchors", "List[Dict]", "A", "Sub-rib attachment points on each rib: [{rib_idx, position, angle}]", "Not in DB", "Phase 10"),
        ("fishbone_category_labels", "List[Dict]", "A", "Category label positions: [{rib_idx, x, y, text}]", "Not in DB", "Phase 10"),
        ("fishbone_branch_symmetry", "bool", "A", "Whether top and bottom branches are symmetric", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 70. TYPE-SPECIFIC: BRIDGE / CONTINUUM / MATURITY MODEL
    # ══════════════════════════════════════════════════════════════════════════
    ("70. TYPE-SPECIFIC: BRIDGE / CONTINUUM", [
        ("bridge_baseline_path", "Dict", "R", "Main baseline or arch path: {path_commands}", "Not in DB", "Phase 10"),
        ("bridge_stage_blocks", "List[Dict]", "A", "Stage blocks along continuum: [{x, y, cx, cy, label}]", "Not in DB", "Phase 10"),
        ("bridge_stage_width_type", "str", "A", "equal or weighted — stage block sizing method", "Not in DB", "Phase 10"),
        ("bridge_deck_curvature", "float", "A", "Bridge deck curvature radius (0 = flat)", "Not in DB", "Phase 10"),
        ("bridge_support_pillars", "List[Dict]", "A", "Support pillar positions: [{x, y, height}]", "Not in DB", "Phase 10"),
        ("bridge_gradient_direction", "str", "A", "Maturity gradient direction: left_to_right, bottom_to_top", "Not in DB", "Phase 10"),
        ("bridge_label_anchors", "List[Dict]", "A", "Label positions per stage: [{stage_idx, x, y}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 71. TYPE-SPECIFIC: MOUNTAIN / PEAK / JOURNEY PATH
    # ══════════════════════════════════════════════════════════════════════════
    ("71. TYPE-SPECIFIC: MOUNTAIN / PEAK", [
        ("mountain_path_points", "List[Dict]", "R", "Polyline/curve control points: [{x, y}]", "Not in DB", "Phase 10"),
        ("mountain_peak_positions", "List[Dict]", "A", "Peak coordinates: [{x, y, label}]", "Not in DB", "Phase 10"),
        ("mountain_slopes", "List[float]", "A", "Ascent/descent slope values between milestones", "Not in DB", "Phase 10"),
        ("mountain_milestone_anchors", "List[Dict]", "A", "Milestone positions on path: [{t, x, y}]", "Not in DB", "Phase 10"),
        ("mountain_terrain_polygon", "str", "R", "Terrain fill polygon path (area under curve)", "Not in DB", "Phase 10"),
        ("mountain_stage_regions", "List[Dict]", "A", "Stage regions under the curve: [{x_start, x_end, area_path}]", "Not in DB", "Phase 10"),
        ("mountain_summit_markers", "List[Dict]", "A", "Summit marker shapes: [{x, y, shape_type}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 72. TYPE-SPECIFIC: WAVE / SINE / CURVED JOURNEY
    # ══════════════════════════════════════════════════════════════════════════
    ("72. TYPE-SPECIFIC: WAVE / SINE", [
        ("wave_amplitude", "float", "A", "Wave amplitude in EMU", "Not in DB", "Phase 10"),
        ("wave_wavelength", "float", "A", "Wavelength in EMU", "Not in DB", "Phase 10"),
        ("wave_phase", "float", "A", "Phase offset in degrees", "Not in DB", "Phase 10"),
        ("wave_crest_positions", "List[Dict]", "A", "Crest coordinates: [{x, y}]", "Not in DB", "Phase 10"),
        ("wave_trough_positions", "List[Dict]", "A", "Trough coordinates: [{x, y}]", "Not in DB", "Phase 10"),
        ("wave_path_thickness", "float", "A", "Wave path stroke thickness in EMU", "Not in DB", "Phase 10"),
        ("wave_milestone_positions", "List[Dict]", "A", "Milestone placements on curve: [{t, x, y}]", "Not in DB", "Phase 10"),
        ("wave_unit_geometry", "Dict", "R", "Repeated wave unit shape geometry for pattern replication", "Not in DB", "Phase 10"),
        ("wave_label_tangent_offsets", "List[Dict]", "A", "Label offsets relative to tangent at each milestone: [{dx, dy}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 73. TYPE-SPECIFIC: SPIRAL / CIRCULAR JOURNEY
    # ══════════════════════════════════════════════════════════════════════════
    ("73. TYPE-SPECIFIC: SPIRAL", [
        ("spiral_center", "Dict", "A", "Spiral center: {x, y} in EMU", "Not in DB", "Phase 10"),
        ("spiral_start_radius", "float", "A", "Starting radius in EMU", "Not in DB", "Phase 10"),
        ("spiral_end_radius", "float", "A", "Ending radius in EMU", "Not in DB", "Phase 10"),
        ("spiral_turn_count", "float", "A", "Number of full turns", "Not in DB", "Phase 10"),
        ("spiral_growth_rate", "float", "A", "Radial growth rate per revolution in EMU", "Not in DB", "Phase 10"),
        ("spiral_angle_per_step", "float", "A", "Angle increment per step/milestone in degrees", "Not in DB", "Phase 10"),
        ("spiral_milestone_positions", "List[Dict]", "A", "Milestone positions: [{angle, radius, x, y}]", "Not in DB", "Phase 10"),
        ("spiral_label_side", "str", "A", "inner or outer — which side labels appear", "Not in DB", "Phase 10"),
        ("spiral_stroke_width_variation", "List[float]", "A", "Stroke width at sampled points (for tapered spirals)", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 74. TYPE-SPECIFIC: INFINITY LOOP / CLOSED-LOOP
    # ══════════════════════════════════════════════════════════════════════════
    ("74. TYPE-SPECIFIC: INFINITY LOOP", [
        ("infinity_left_radius", "float", "A", "Left loop radius in EMU", "Not in DB", "Phase 10"),
        ("infinity_right_radius", "float", "A", "Right loop radius in EMU", "Not in DB", "Phase 10"),
        ("infinity_crossover", "Dict", "A", "Crossover coordinates: {x, y} in EMU", "Not in DB", "Phase 10"),
        ("infinity_loop_thickness", "float", "A", "Loop band thickness in EMU", "Not in DB", "Phase 10"),
        ("infinity_symmetry", "bool", "A", "Whether left and right loops are symmetric", "Not in DB", "Phase 10"),
        ("infinity_node_positions", "List[Dict]", "A", "Node positions on loop: [{t, x, y, loop_side}]", "Not in DB", "Phase 10"),
        ("infinity_label_anchors", "List[Dict]", "A", "Label anchor positions: [{node_id, x, y}]", "Not in DB", "Phase 10"),
        ("infinity_direction_arrows", "List[Dict]", "A", "Direction arrows on loop: [{position, angle}]", "Not in DB", "Phase 10"),
        ("infinity_turn_continuity", "bool", "A", "Whether the path is continuous through the crossover", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 75. TYPE-SPECIFIC: COMPARISON (BEFORE/AFTER, PROS/CONS)
    # ══════════════════════════════════════════════════════════════════════════
    ("75. TYPE-SPECIFIC: COMPARISON", [
        ("comparison_panel_count", "int", "A", "Number of comparison panels (usually 2)", "Not in DB", "Phase 10"),
        ("comparison_panel_widths", "List[float]", "A", "Width of each panel in EMU", "Not in DB", "Phase 10"),
        ("comparison_divider", "Dict", "A", "Central divider: {x, y, height, thickness, style}", "Not in DB", "Phase 10"),
        ("comparison_mirrored", "bool", "A", "Whether geometry is mirrored across divider", "Not in DB", "Phase 10"),
        ("comparison_icon_alignment", "Dict", "A", "Icon alignment rules: {side, spacing, baseline_y}", "Not in DB", "Phase 10"),
        ("comparison_arrow_directions", "List[str]", "A", "Direction of opposing arrows: [left, right]", "Not in DB", "Phase 10"),
        ("comparison_shared_baseline", "float", "A", "Shared baseline Y-coordinate for alignment", "Not in DB", "Phase 10"),
        ("comparison_internal_spacing", "Dict", "A", "Internal spacing equivalence: {left_spacing, right_spacing, balanced}", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 76. TYPE-SPECIFIC: TABLE INFOGRAPHIC
    # ══════════════════════════════════════════════════════════════════════════
    ("76. TYPE-SPECIFIC: TABLE INFOGRAPHIC", [
        ("table_infog_outer_bbox", "Dict", "A", "Table outer bounding box: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("table_infog_row_heights", "List[float]", "A", "Height of each row in EMU", "Not in DB", "Phase 10"),
        ("table_infog_col_widths", "List[float]", "A", "Width of each column in EMU", "Not in DB", "Phase 10"),
        ("table_infog_merged_cells", "List[Dict]", "A", "Merged cell spans: [{row, col, row_span, col_span}]", "Not in DB", "Phase 10"),
        ("table_infog_header_bands", "List[Dict]", "A", "Header band fills and positions", "Not in DB", "Phase 10"),
        ("table_infog_divider_positions", "List[Dict]", "A", "Row/column divider line positions", "Not in DB", "Phase 10"),
        ("table_infog_icon_text_slots", "List[Dict]", "A", "Icon and text placement slots inside cells: [{row, col, slot_type, bbox}]", "Not in DB", "Phase 10"),
        ("table_infog_grouping_bands", "List[Dict]", "A", "Row/column grouping band fills", "Not in DB", "Phase 10"),
        ("table_infog_callout_cells", "List[Dict]", "A", "Callout cells: [{row, col, leader_path}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 77. TYPE-SPECIFIC: KPI CARDS / METRIC TILES
    # ══════════════════════════════════════════════════════════════════════════
    ("77. TYPE-SPECIFIC: KPI CARDS", [
        ("kpi_card_size", "Dict", "A", "Individual card size: {cx, cy} in EMU", "Not in DB", "Phase 10"),
        ("kpi_grid_placement", "List[Dict]", "A", "Grid placement per card: [{row, col, x, y}]", "Not in DB", "Phase 10"),
        ("kpi_internal_zones", "Dict", "A", "Internal zone layout: {icon_bbox, value_bbox, title_bbox, delta_bbox}", "Not in DB", "Phase 10"),
        ("kpi_progress_bar_bbox", "Dict", "A", "Progress bar bounding box within card: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("kpi_mini_chart_bbox", "Dict", "A", "Mini-chart/sparkline bounding box: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("kpi_corner_badge_position", "Dict", "A", "Corner badge position: {corner, offset_x, offset_y}", "Not in DB", "Phase 10"),
        ("kpi_alignment_grid", "Dict", "A", "Alignment grid: {col_count, row_count, gutter}", "Not in DB", "Phase 10"),
        ("kpi_template_offsets", "List[Dict]", "A", "Repeated card template offsets: [{dx, dy}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 78. TYPE-SPECIFIC: GAUGE / SPEEDOMETER
    # ══════════════════════════════════════════════════════════════════════════
    ("78. TYPE-SPECIFIC: GAUGE / SPEEDOMETER", [
        ("gauge_center", "Dict", "A", "Center point: {x, y} in EMU", "Not in DB", "Phase 10"),
        ("gauge_outer_radius", "float", "A", "Outer radius in EMU", "Not in DB", "Phase 10"),
        ("gauge_inner_radius", "float", "A", "Inner radius in EMU", "Not in DB", "Phase 10"),
        ("gauge_sweep_angle", "float", "A", "Total sweep angle in degrees (e.g., 180 for semicircle)", "Not in DB", "Phase 10"),
        ("gauge_zero_angle", "float", "A", "Angle where zero/min value starts in degrees", "Not in DB", "Phase 10"),
        ("gauge_max_angle", "float", "A", "Angle where max value ends in degrees", "Not in DB", "Phase 10"),
        ("gauge_needle_pivot", "Dict", "A", "Needle pivot point: {x, y} in EMU", "Not in DB", "Phase 10"),
        ("gauge_needle_length", "float", "A", "Needle length in EMU", "Not in DB", "Phase 10"),
        ("gauge_needle_angle", "float", "A", "Current needle angle in degrees", "Not in DB", "Phase 10"),
        ("gauge_tick_positions", "List[float]", "A", "Tick mark positions as angles in degrees", "Not in DB", "Phase 10"),
        ("gauge_threshold_bands", "List[Dict]", "A", "Colored threshold bands: [{start_angle, end_angle, color}]", "Not in DB", "Phase 10"),
        ("gauge_label_anchors", "List[Dict]", "A", "Label positions: [{angle, x, y}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 79. TYPE-SPECIFIC: THERMOMETER / PROGRESS FILL
    # ══════════════════════════════════════════════════════════════════════════
    ("79. TYPE-SPECIFIC: THERMOMETER", [
        ("thermo_tube_bbox", "Dict", "A", "Tube bounding box: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("thermo_bulb_radius", "float", "A", "Bulb radius at bottom in EMU", "Not in DB", "Phase 10"),
        ("thermo_fill_height_ratio", "float", "A", "Current fill height as ratio of total tube height (0.0-1.0)", "Not in DB", "Phase 10"),
        ("thermo_scale_ticks", "List[float]", "A", "Scale tick positions as Y-coordinates", "Not in DB", "Phase 10"),
        ("thermo_cap_geometry", "Dict", "R", "Top cap shape geometry", "Not in DB", "Phase 10"),
        ("thermo_threshold_markers", "List[Dict]", "A", "Threshold markers: [{y_position, label, color}]", "Not in DB", "Phase 10"),
        ("thermo_label_anchors", "List[Dict]", "A", "Label positions at scale ticks: [{tick_idx, x, y}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 80. TYPE-SPECIFIC: BATTERY / SEGMENTED PROGRESS
    # ══════════════════════════════════════════════════════════════════════════
    ("80. TYPE-SPECIFIC: BATTERY / PROGRESS BAR", [
        ("battery_shell_bbox", "Dict", "A", "Outer shell bounding box: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("battery_terminal_cap", "Dict", "A", "Terminal cap size and position: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("battery_segment_count", "int", "A", "Number of segments inside the battery", "Not in DB", "Phase 10"),
        ("battery_segment_gap", "float", "A", "Gap between segments in EMU", "Not in DB", "Phase 10"),
        ("battery_fill_index", "int", "A", "Index of the current fill segment (0-based)", "Not in DB", "Phase 10"),
        ("battery_fill_direction", "str", "A", "left_to_right, bottom_to_top, etc.", "Not in DB", "Phase 10"),
        ("battery_corner_radii", "float", "A", "Rounded-corner radius of shell in EMU", "Not in DB", "Phase 10"),
        ("battery_overlay_icons", "List[Dict]", "A", "Overlay icon positions: [{icon_type, x, y}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 81. TYPE-SPECIFIC: LAYER CAKE / STACKED ARCHITECTURE
    # ══════════════════════════════════════════════════════════════════════════
    ("81. TYPE-SPECIFIC: LAYER CAKE / STACKED", [
        ("layer_count", "int", "A", "Number of stacked layers", "Not in DB", "Phase 10"),
        ("layer_heights", "List[float]", "A", "Height of each layer in EMU", "Not in DB", "Phase 10"),
        ("layer_widths", "List[float]", "A", "Width of each layer in EMU", "Not in DB", "Phase 10"),
        ("layer_centerline_x", "float", "A", "Alignment centerline X-coordinate", "Not in DB", "Phase 10"),
        ("layer_inset_per_level", "List[float]", "A", "Horizontal inset per layer level in EMU (for pyramid-like stacking)", "Not in DB", "Phase 10"),
        ("layer_3d_depth_offset", "Dict", "A", "3D depth offset: {dx, dy} in EMU for isometric effect", "Not in DB", "Phase 10"),
        ("layer_connector_anchors", "List[Dict]", "A", "Connector anchor points between layers: [{from_layer, to_layer, x, y}]", "Not in DB", "Phase 10"),
        ("layer_side_face_polygons", "List[Dict]", "R", "Side-face polygon paths for depth effect per layer", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 82. TYPE-SPECIFIC: NESTED CONTAINERS / BOXES-WITHIN-BOXES
    # ══════════════════════════════════════════════════════════════════════════
    ("82. TYPE-SPECIFIC: NESTED CONTAINERS", [
        ("nested_container_tree", "List[Dict]", "A", "Parent-child container tree: [{id, parent_id, depth}]", "Not in DB", "Phase 10"),
        ("nested_inset_per_level", "List[float]", "A", "Inset/margin per nesting level in EMU", "Not in DB", "Phase 10"),
        ("nested_border_offsets", "List[Dict]", "A", "Border offset per container: [{id, left, top, right, bottom}]", "Not in DB", "Phase 10"),
        ("nested_padding", "List[Dict]", "A", "Padding between nested shells: [{id, padding}]", "Not in DB", "Phase 10"),
        ("nested_title_bar_bboxes", "List[Dict]", "A", "Title bar bounding boxes per container: [{id, bbox}]", "Not in DB", "Phase 10"),
        ("nested_containment_depth", "int", "A", "Maximum nesting depth", "Not in DB", "Phase 10"),
        ("nested_overlap_exceptions", "List[Dict]", "A", "Elements that break containment nesting: [{child_id, overlaps_with}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 83. TYPE-SPECIFIC: CALLOUT CLUSTER / ANNOTATION
    # ══════════════════════════════════════════════════════════════════════════
    ("83. TYPE-SPECIFIC: CALLOUT CLUSTER", [
        ("callout_primary_bbox", "Dict", "A", "Primary object bounding box: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("callout_anchor_points", "List[Dict]", "A", "Callout line anchor points on primary: [{x, y}]", "Not in DB", "Phase 10"),
        ("callout_box_bboxes", "List[Dict]", "A", "Callout box bounding boxes: [{x, y, cx, cy}]", "Not in DB", "Phase 10"),
        ("callout_leader_type", "str", "A", "Leader path type: straight, elbow, curve", "Not in DB", "Phase 10"),
        ("callout_side_placement", "List[str]", "A", "Which side each callout is on: [left, right, above, below]", "Not in DB", "Phase 10"),
        ("callout_collision_offsets", "List[Dict]", "A", "Collision-avoidance offsets: [{callout_idx, dx, dy}]", "Not in DB", "Phase 10"),
        ("callout_numbering_badges", "List[Dict]", "A", "Numbering badge positions: [{callout_idx, x, y, shape}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 84. TYPE-SPECIFIC: PHOTO / PICTURE INFOGRAPHIC
    # ══════════════════════════════════════════════════════════════════════════
    ("84. TYPE-SPECIFIC: PHOTO / PICTURE", [
        ("photo_frame_geometry", "Dict", "R", "Image frame shape geometry path", "Not in DB", "Phase 10"),
        ("photo_crop_mask_path", "str", "R", "Crop mask path as serialized commands", "Not in DB", "Phase 10"),
        ("photo_fit_box", "Dict", "A", "Picture-fit bounding box: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("photo_content_rect", "Dict", "A", "Image content rectangle after cropping: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("photo_aspect_treatment", "str", "A", "fill, fit, stretch, or tile — how image fits frame", "Not in DB", "Phase 10"),
        ("photo_clipping_path", "str", "R", "Clipping path for non-rectangular crops", "Not in DB", "Phase 10"),
        ("photo_caption_zone", "Dict", "A", "Caption area bounding box: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("photo_border_inset", "Dict", "A", "Border inset from frame edge: {left, top, right, bottom}", "Not in DB", "Phase 10"),
        ("photo_grid_logic", "Dict", "A", "Repeated picture grid: {rows, cols, spacing, pattern}", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 85. TYPE-SPECIFIC: DEVICE / BROWSER MOCKUP
    # ══════════════════════════════════════════════════════════════════════════
    ("85. TYPE-SPECIFIC: DEVICE MOCKUP", [
        ("device_frame_path", "str", "R", "Outer device frame shape path", "Not in DB", "Phase 10"),
        ("device_screen_inset", "Dict", "A", "Screen inset rectangle: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("device_notch_positions", "List[Dict]", "A", "Notch/camera/button positions: [{type, x, y, cx, cy}]", "Not in DB", "Phase 10"),
        ("device_bezel_thickness", "Dict", "A", "Bezel thickness: {top, right, bottom, left} in EMU", "Not in DB", "Phase 10"),
        ("device_shadow_offset", "Dict", "A", "Device shadow offset: {dx, dy, blur}", "Not in DB", "Phase 10"),
        ("device_label_callouts", "List[Dict]", "A", "Label callout positions: [{x, y, leader_path}]", "Not in DB", "Phase 10"),
        ("device_multi_overlap_order", "List[int]", "A", "Z-order for multi-device overlapping display", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 86. TYPE-SPECIFIC: MAP INFOGRAPHIC
    # ══════════════════════════════════════════════════════════════════════════
    ("86. TYPE-SPECIFIC: MAP INFOGRAPHIC", [
        ("map_region_paths", "List[Dict]", "R", "Path per region: [{region_id, path_commands}]", "Not in DB", "Phase 10"),
        ("map_projection_scale", "Dict", "A", "Projection/scale used in slide space: {type, center, scale_factor}", "Not in DB", "Phase 10"),
        ("map_region_centroids", "List[Dict]", "A", "Region centroids: [{region_id, x, y}]", "Not in DB", "Phase 10"),
        ("map_pin_coordinates", "List[Dict]", "A", "Pin/marker positions: [{x, y, label}]", "Not in DB", "Phase 10"),
        ("map_callout_leaders", "List[Dict]", "R", "Callout leader paths from pins: [{pin_idx, path}]", "Not in DB", "Phase 10"),
        ("map_region_grouping", "List[Dict]", "A", "Region grouping: [{group_id, region_ids}]", "Not in DB", "Phase 10"),
        ("map_inset_bbox", "Dict", "A", "Inset map bounding box: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("map_legend_geometry", "Dict", "A", "Choropleth legend bounding box and structure", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 87. TYPE-SPECIFIC: CALENDAR / SCHEDULE GRID
    # ══════════════════════════════════════════════════════════════════════════
    ("87. TYPE-SPECIFIC: CALENDAR", [
        ("calendar_cell_grid", "Dict", "A", "Grid structure: {rows, cols, cell_width, cell_height}", "Not in DB", "Phase 10"),
        ("calendar_header_bands", "List[Dict]", "A", "Header band fills and positions (day-of-week row, month title)", "Not in DB", "Phase 10"),
        ("calendar_date_anchors", "List[Dict]", "A", "Date number anchor positions per cell: [{row, col, x, y}]", "Not in DB", "Phase 10"),
        ("calendar_event_spans", "List[Dict]", "A", "Event bar spans: [{row, col_start, col_end, y, height}]", "Not in DB", "Phase 10"),
        ("calendar_merged_dates", "List[Dict]", "A", "Merged date cells for multi-day events", "Not in DB", "Phase 10"),
        ("calendar_banding", "Dict", "A", "Weekend/weekday banding: {weekend_fill, weekday_fill}", "Not in DB", "Phase 10"),
        ("calendar_month_title_bbox", "Dict", "A", "Month title bounding box: {x, y, cx, cy}", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 88. TYPE-SPECIFIC: PYRAMID LIST / TEXT-OVER-SHAPE HYBRID
    # ══════════════════════════════════════════════════════════════════════════
    ("88. TYPE-SPECIFIC: PYRAMID LIST / HYBRID", [
        ("hybrid_background_shape", "Dict", "R", "Background pyramid/cone shape geometry path and bbox", "Not in DB", "Phase 10"),
        ("hybrid_tier_boundaries", "List[float]", "A", "Tier boundary Y-positions on the background shape", "Not in DB", "Phase 10"),
        ("hybrid_overlay_card_bboxes", "List[Dict]", "A", "Overlaid label rectangle bounding boxes: [{x, y, cx, cy}]", "Not in DB", "Phase 10"),
        ("hybrid_connector_leaders", "List[Dict]", "A", "Connector leaders from tiers to overlay cards: [{tier, card, path}]", "Not in DB", "Phase 10"),
        ("hybrid_centroid_offsets", "List[Dict]", "A", "Relative offsets of cards from tier centroids: [{tier, dx, dy}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 89. TYPE-SPECIFIC: SMARTART-NATIVE DIAGRAMS
    # ══════════════════════════════════════════════════════════════════════════
    ("89. TYPE-SPECIFIC: SMARTART-NATIVE", [
        ("smartart_layout_type", "str", "A", "SmartArt layout identifier (List, Process, Cycle, Hierarchy, etc.)", "Not in DB", "Phase 10"),
        ("smartart_layout_uri", "str", "R", "SmartArt layout URI from dgm:layoutDef", "Not in DB", "Phase 10"),
        ("smartart_node_hierarchy", "List[Dict]", "A", "Node hierarchy: [{node_id, parent_id, depth, order}]", "Not in DB", "Phase 10"),
        ("smartart_node_count", "int", "A", "Number of SmartArt nodes", "Not in DB", "Phase 10"),
        ("smartart_rendered_node_paths", "List[Dict]", "R", "Flattened rendered geometry per node: [{node_id, path, fill, stroke}]", "Not in DB", "Phase 10"),
        ("smartart_rendered_connectors", "List[Dict]", "R", "Rendered connector paths: [{from_id, to_id, path}]", "Not in DB", "Phase 10"),
        ("smartart_rendered_labels", "List[Dict]", "R", "Rendered label boxes: [{node_id, bbox, text}]", "Not in DB", "Phase 10"),
        ("smartart_group_transforms", "List[Dict]", "R", "Group transforms applied to SmartArt rendering: [{group_id, xfrm}]", "Not in DB", "Phase 10"),
        ("smartart_routed_paths", "List[str]", "R", "Actual routed connector paths after SmartArt layout engine", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 90. TYPE-SPECIFIC: GROUPED COMPOSITE INFOGRAPHIC
    # ══════════════════════════════════════════════════════════════════════════
    ("90. TYPE-SPECIFIC: GROUPED COMPOSITE", [
        ("composite_group_bbox", "Dict", "A", "Group bounding box: {x, y, cx, cy}", "Not in DB", "Phase 10"),
        ("composite_child_transforms", "List[Dict]", "R", "Child-local transforms: [{child_id, off, ext, chOff, chExt}]", "Not in DB", "Phase 10"),
        ("composite_child_order", "List[int]", "A", "Child ordering within group (rendering order)", "Not in DB", "Phase 10"),
        ("composite_child_clipping", "List[Dict]", "A", "Per-child clipping rectangles within group", "Not in DB", "Phase 10"),
        ("composite_inherited_rotation", "float", "A", "Rotation inherited from parent group in degrees", "Not in DB", "Phase 10"),
        ("composite_inherited_flip", "Dict", "A", "Inherited flip: {flipH, flipV}", "Not in DB", "Phase 10"),
        ("composite_nested_depth", "int", "A", "Nesting depth of group hierarchy", "Not in DB", "Phase 10"),
        ("composite_normalized_children", "List[Dict]", "A", "Normalized child positions relative to group: [{child_id, x_ratio, y_ratio, cx_ratio, cy_ratio}]", "Not in DB", "Phase 10"),
        ("composite_anchor_point", "Dict", "A", "Group anchor point for alignment: {x, y}", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 91. TYPE-SPECIFIC: CONNECTOR-DRIVEN INFOGRAPHIC
    # ══════════════════════════════════════════════════════════════════════════
    ("91. TYPE-SPECIFIC: CONNECTOR-DRIVEN", [
        ("connector_rendered_points", "List[Dict]", "R", "Actual rendered connector path points: [{connector_id, points}]", "Not in DB", "Phase 10"),
        ("connector_source_target_ids", "List[Dict]", "A", "Source/target shape IDs: [{connector_id, source_id, target_id}]", "Not in DB", "Phase 10"),
        ("connector_site_indices", "List[Dict]", "A", "Connection-site indices: [{connector_id, source_site, target_site}]", "Not in DB", "Phase 10"),
        ("connector_elbow_points", "List[Dict]", "R", "Elbow/bend point coordinates: [{connector_id, bend_points}]", "Not in DB", "Phase 10"),
        ("connector_spline_controls", "List[Dict]", "R", "Spline control points for curved connectors: [{connector_id, controls}]", "Not in DB", "Phase 10"),
        ("connector_arrowheads", "List[Dict]", "A", "Arrowhead properties: [{connector_id, head_type, tail_type}]", "Not in DB", "Phase 10"),
        ("connector_label_anchors", "List[Dict]", "A", "Label anchor positions on connectors: [{connector_id, t, x, y}]", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 92. TYPE-SPECIFIC: CUSTOM / FREEFORM ELEMENT
    # ══════════════════════════════════════════════════════════════════════════
    ("92. TYPE-SPECIFIC: CUSTOM / FREEFORM", [
        ("freeform_path_commands", "List[Dict]", "R", "Full path command list: [{type, coords, close}] — move, line, arc, bezier", "Not in DB", "Phase 10"),
        ("freeform_guide_formulas", "List[str]", "R", "Guide formulas from custGeom gdLst — mathematical constraint relationships", "Not in DB", "Phase 10"),
        ("freeform_adjust_handles", "List[Dict]", "A", "Adjust handles: [{name, min, max, current_value}]", "Not in DB", "Phase 10"),
        ("freeform_inscribed_rect", "Dict", "A", "Inscribed text rectangle: {l, t, r, b} in shape-local coordinates", "Not in DB", "Phase 10"),
        ("freeform_connection_sites", "List[Dict]", "A", "Connection sites: [{x, y, angle}] on shape perimeter", "Not in DB", "Phase 10"),
        ("freeform_local_coord_system", "Dict", "R", "Local coordinate system: {width, height} of the path space", "Not in DB", "Phase 10"),
        ("freeform_handle_ranges", "List[Dict]", "A", "Handle parameter ranges: [{handle, min_val, max_val}]", "Not in DB", "Phase 10"),
        ("freeform_normalized_path", "str", "A", "Normalized path for shape matching (scale-invariant)", "Not in DB", "Phase 10"),
        ("freeform_winding_order", "str", "A", "Winding order: clockwise or counterclockwise", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 93. TYPE-SPECIFIC: STACKED BLOCKS / LEGO / BRICKS
    # ══════════════════════════════════════════════════════════════════════════
    ("93. TYPE-SPECIFIC: STACKED BLOCKS", [
        ("blocks_dimensions", "Dict", "A", "Individual block size: {cx, cy} in EMU", "Not in DB", "Phase 10"),
        ("blocks_course_offsets", "List[float]", "A", "Vertical offset of each course/row in EMU", "Not in DB", "Phase 10"),
        ("blocks_seam_lines", "List[Dict]", "A", "Seam/mortar line positions: [{x1, y1, x2, y2}]", "Not in DB", "Phase 10"),
        ("blocks_row_col_counts", "Dict", "A", "Grid: {rows, cols_per_row}", "Not in DB", "Phase 10"),
        ("blocks_stagger_pattern", "str", "A", "Stagger pattern: none, half_offset, third_offset", "Not in DB", "Phase 10"),
        ("blocks_connector_studs", "List[Dict]", "A", "Decorative stud positions (LEGO-style): [{x, y, radius}]", "Not in DB", "Phase 10"),
        ("blocks_size_uniformity", "str", "A", "equal or variable — whether all blocks are same size", "Not in DB", "Phase 10"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 94. COMPANION FAMILY SYSTEM (Phase 13)
    # ══════════════════════════════════════════════════════════════════════════
    ("94. COMPANION FAMILY SYSTEM", [
        # ── Per-element family membership (DB columns) ──
        ("companion_family_id", "int", "A", "Index into companion_families array — links element to its structural family (NULL = not in a family)", "shape_elements.companion_family_id", "Phase 13"),
        ("companion_member_idx", "int", "A", "0-based order within family, sorted by stage proximity", "shape_elements.companion_member_idx", "Phase 13"),
        # ── Family-level fields (stored in canonical_geometry.companion_families) ──
        ("cf_signature_hash", "str", "A", "Compact structural fingerprint: tag_childCount_sizeBucket_preset", "canonical_geometry.companion_families[].signature_hash", "Phase 13"),
        ("cf_source_count", "int", "A", "Number of family members in source template", "canonical_geometry.companion_families[].source_count", "Phase 13"),
        ("cf_count_relationship", "str", "A", "Relationship to stage count: 1:1, 2:1, partial, singleton, no_alignment", "canonical_geometry.companion_families[].count_relationship", "Phase 13"),
        ("cf_transform_pattern", "str", "A", "Inferred placement pattern: constant, alternating, progressive, rotational, mirrored, clustered, per_instance", "canonical_geometry.companion_families[].transform_pattern", "Phase 13"),
        ("cf_transform_params", "Dict", "A", "Pattern-specific parameters: first_side_a, offset_a/b, angular_offset, interpolation_fn, etc.", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        # ── Per-member fields (stored in companion_families[].members[]) ──
        ("cf_member_element_id", "str", "A", "Reference to shape_elements.id for this family member", "canonical_geometry.companion_families[].members[].element_id", "Phase 13"),
        ("cf_member_stage_index", "int", "A", "1-based stage this member is assigned to (by spatial proximity)", "canonical_geometry.companion_families[].members[].stage_index", "Phase 13"),
        ("cf_member_dx", "int", "A", "Raw X offset from stage center to member center (EMU)", "canonical_geometry.companion_families[].members[].dx", "Phase 13"),
        ("cf_member_dy", "int", "A", "Raw Y offset from stage center to member center (EMU)", "canonical_geometry.companion_families[].members[].dy", "Phase 13"),
        ("cf_member_dx_ratio", "float", "A", "Normalized X offset: dx / avg_stage_cx (scale-invariant)", "canonical_geometry.companion_families[].members[].dx_ratio", "Phase 13"),
        ("cf_member_dy_ratio", "float", "A", "Normalized Y offset: dy / avg_stage_cy (scale-invariant)", "canonical_geometry.companion_families[].members[].dy_ratio", "Phase 13"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 95. STRUCTURAL SIGNATURE (Phase 13 — Element Fingerprinting)
    # ══════════════════════════════════════════════════════════════════════════
    ("95. STRUCTURAL SIGNATURE", [
        ("sig_tag", "str", "A", "XML element type: sp, grpSp, cxnSp, pic", "In-memory (ElementSignature)", "Phase 13"),
        ("sig_n_children_grp", "int", "A", "Count of child group elements in this shape", "In-memory (ElementSignature)", "Phase 13"),
        ("sig_n_children_sp", "int", "A", "Count of child shape elements", "In-memory (ElementSignature)", "Phase 13"),
        ("sig_n_children_cxn", "int", "A", "Count of child connector elements", "In-memory (ElementSignature)", "Phase 13"),
        ("sig_n_children_pic", "int", "A", "Count of child picture elements", "In-memory (ElementSignature)", "Phase 13"),
        ("sig_approx_cx", "int", "A", "Width rounded to 50,000 EMU buckets for size-class matching", "In-memory (ElementSignature)", "Phase 13"),
        ("sig_approx_cy", "int", "A", "Height rounded to 50,000 EMU buckets for size-class matching", "In-memory (ElementSignature)", "Phase 13"),
        ("sig_prst_geom", "str", "A", "Preset geometry type (rect, roundRect, chevron, etc.) or empty", "In-memory (ElementSignature)", "Phase 13"),
        ("sig_has_text", "bool", "A", "Whether element contains txBody with text content", "In-memory (ElementSignature)", "Phase 13"),
        ("sig_has_image", "bool", "A", "Whether element contains blipFill (embedded image)", "In-memory (ElementSignature)", "Phase 13"),
        ("sig_child_tag_sequence", "str", "A", "Sorted child tag types for deeper structural fingerprinting", "In-memory (ElementSignature)", "Phase 13"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 96. TRANSFORM PATTERN VOCABULARY (Phase 13 — Detected Placement Rules)
    # ══════════════════════════════════════════════════════════════════════════
    ("96. TRANSFORM PATTERN VOCABULARY", [
        ("tp_constant_dx_ratio", "float", "A", "Constant pattern: uniform X offset ratio applied to all target stages", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_constant_dy_ratio", "float", "A", "Constant pattern: uniform Y offset ratio applied to all target stages", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_alternating_first_side_a", "bool", "A", "Alternating pattern: True = stage 1 on side A (right/below)", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_alternating_offset_a", "Dict", "A", "Alternating pattern: side A offset {dx_ratio, dy_ratio}", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_alternating_offset_b", "Dict", "A", "Alternating pattern: side B offset {dx_ratio, dy_ratio}", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_progressive_start_dx", "float", "A", "Progressive pattern: X offset at stage 0 (beginning)", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_progressive_end_dx", "float", "A", "Progressive pattern: X offset at stage N-1 (end)", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_progressive_start_dy", "float", "A", "Progressive pattern: Y offset at stage 0 (beginning)", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_progressive_end_dy", "float", "A", "Progressive pattern: Y offset at stage N-1 (end)", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_rotational_angular_offset", "float", "A", "Rotational pattern: fixed angular offset (degrees) from stage angle to companion", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_rotational_radial_offset", "float", "A", "Rotational pattern: radial distance offset ratio from center", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_mirrored_axis", "str", "A", "Mirrored pattern: axis of symmetry — x (vertical mirror) or y (horizontal mirror)", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_clustered_anchor", "str", "A", "Clustered/legend pattern: anchor position — left, right, top, bottom, center", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_clustered_layout", "str", "A", "Clustered/legend pattern: internal layout — vertical_stack, horizontal_row, grid", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        ("tp_per_instance_offsets", "List[Dict]", "A", "Per-instance pattern: individual {dx_ratio, dy_ratio} for each member when no pattern detected", "canonical_geometry.companion_families[].transform_params", "Phase 13"),
        # ── Phase 14 additions: Universal Companion Placement ──
        ("cf_alternation_axis", "str", "A", "Which axis alternates: 'cross' (cross-axis relative to template axis). Enables axis-aware alternating detection for any topology", "canonical_geometry.companion_families[].transform_params", "Phase 14a"),
        ("cf_detection_method", "str", "A", "How pattern was detected: 'sign_alternation' (strict), 'sign_grouping' (relaxed), 'dot_product' (radial). Audit trail for debugging", "canonical_geometry.companion_families[].transform_params", "Phase 14c"),
        ("tp_radial_outward_distance", "float", "A", "Radial-outward pattern: distance ratio from center to companion. Companion placed along stage-to-center vector at this ratio × avg_stage_size", "canonical_geometry.companion_families[].transform_params", "Phase 14c"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 95. OPAQUE INTERNAL COMPANIONS (Phase 14b)
    # ══════════════════════════════════════════════════════════════════════════
    ("95. OPAQUE INTERNAL COMPANIONS", [
        ("opaque_internal_companions", "List[Dict]", "A", "Internal companion sub-groups within opaque stage groups — detected by cross-stage structural comparison", "canonical_geometry.opaque_internal_companions", "Phase 14b"),
        ("oic_family_id", "int", "A", "Index of internal companion family within opaque_internal_companions array", "canonical_geometry.opaque_internal_companions[].family_id", "Phase 14b"),
        ("oic_child_index", "int", "A", "Index of companion child within each stage group's direct children", "canonical_geometry.opaque_internal_companions[].child_index_in_stage", "Phase 14b"),
        ("oic_signature_hash", "str", "A", "Compact structural fingerprint of internal companion sub-group", "canonical_geometry.opaque_internal_companions[].signature_hash", "Phase 14b"),
        ("oic_placement_pattern", "str", "A", "Cross-stage placement pattern: alternating, constant, progressive. Same detection logic as companion families but in chExt coordinate space", "canonical_geometry.opaque_internal_companions[].placement_pattern", "Phase 14b"),
        ("oic_placement_params", "Dict", "A", "Pattern-specific parameters: offset ratios in parent group's chExt coordinate space (not slide coordinates)", "canonical_geometry.opaque_internal_companions[].placement_params", "Phase 14b"),
        ("oic_source_positions", "List[Dict]", "A", "Raw per-stage positions as ratios within parent chExt for fallback: [{stage_index, x_ratio, y_ratio}]", "canonical_geometry.opaque_internal_companions[].source_positions", "Phase 14b"),
    ]),

    # ══════════════════════════════════════════════════════════════════════════
    # 96. PROTECTED REGIONS / SLIDE BOUNDARY AWARENESS (Phase 14d)
    # ══════════════════════════════════════════════════════════════════════════
    ("96. PROTECTED REGIONS", [
        ("protected_regions", "List[Dict]", "A", "Title/footer/margin bounding boxes to avoid when placing companions. Detected from title/subtitle/footer element positions during learning", "canonical_geometry.protected_regions", "Phase 14d"),
        ("pr_role", "str", "A", "Region role: title, subtitle, footer, slide_number, margin_left, margin_right", "canonical_geometry.protected_regions[].role", "Phase 14d"),
        ("pr_y_min", "int", "A", "Top edge of protected region (EMU). Companions must not overlap y_min..y_max", "canonical_geometry.protected_regions[].y_min", "Phase 14d"),
        ("pr_y_max", "int", "A", "Bottom edge of protected region (EMU)", "canonical_geometry.protected_regions[].y_max", "Phase 14d"),
        ("pr_x_min", "int", "A", "Left edge of protected region (EMU)", "canonical_geometry.protected_regions[].x_min", "Phase 14d"),
        ("pr_x_max", "int", "A", "Right edge of protected region (EMU)", "canonical_geometry.protected_regions[].x_max", "Phase 14d"),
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

    out_path = Path(__file__).parent.parent / "docs" / "template_genome.xlsx"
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
