"""Generate the overlay color taxonomy Excel reference file.

Outputs: D:/Infotrain/Upload/overlay_color_taxonomy.xlsx

6 sheets:
  1. Semantic Types — the main reference (55+ rows)
  2. Source Colors — where elements come from
  3. Element Tags — raw OOXML element types
  4. Role Colors — detection-assigned roles (Phase 5+)
  5. Flag Indicators — behavioral modifiers
  6. Preset Families — which OOXML presets map to which semantic type
"""

import sys
sys.stdout.reconfigure(encoding="utf-8")

import openpyxl
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter

wb = openpyxl.Workbook()

# ---------------------------------------------------------------------------
#  Styling helpers
# ---------------------------------------------------------------------------
thin_border = Border(
    left=Side(style="thin"), right=Side(style="thin"),
    top=Side(style="thin"), bottom=Side(style="thin"),
)
header_fill = PatternFill(start_color="2F5496", end_color="2F5496", fill_type="solid")
header_font = Font(bold=True, color="FFFFFF", size=11)


def write_header(ws, cols):
    for i, col in enumerate(cols, 1):
        c = ws.cell(row=1, column=i, value=col)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = thin_border
    ws.row_dimensions[1].height = 30


def write_row(ws, row, values, rgb=None):
    for i, val in enumerate(values, 1):
        c = ws.cell(row=row, column=i, value=val)
        c.border = thin_border
        c.alignment = Alignment(vertical="center", wrap_text=True)
    # Color swatch in last column
    if rgb:
        swatch_col = len(values) + 1
        hex_color = f"{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"
        c = ws.cell(row=row, column=swatch_col)
        c.fill = PatternFill(start_color=hex_color, end_color=hex_color, fill_type="solid")
        c.border = thin_border
        c.value = ""


def set_col_widths(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


# ---------------------------------------------------------------------------
#  Sheet 1: Semantic Types
# ---------------------------------------------------------------------------
ws1 = wb.active
ws1.title = "Semantic Types"

cols1 = [
    "Category", "Type Key", "Display Name", "Description",
    "OOXML Source", "Color Hex", "R", "G", "B",
    "Fill Alpha", "Border Alpha", "Swatch",
]
write_header(ws1, cols1)

# (category, key, display_name, description, ooxml_source, r, g, b, fill_alpha, border_alpha)
semantic_data = [
    # --- Placeholders ---
    ("Placeholder", "ph_title", "Title", "Primary slide title placeholder",
     'sp with ph type="title"', 220, 60, 60, 60, 200),
    ("Placeholder", "ph_ctrTitle", "Center Title", "Centered title placeholder (title slides)",
     'sp with ph type="ctrTitle"', 220, 60, 60, 60, 200),
    ("Placeholder", "ph_subTitle", "Subtitle", "Subtitle placeholder",
     'sp with ph type="subTitle"', 255, 100, 100, 60, 200),
    ("Placeholder", "ph_body", "Body Text", "Body text / content placeholder",
     'sp with ph type="body"', 180, 80, 80, 60, 200),
    ("Placeholder", "ph_dt", "Date", "Date/time display placeholder",
     'sp with ph type="dt"', 160, 160, 160, 60, 200),
    ("Placeholder", "ph_ftr", "Footer", "Footer text placeholder",
     'sp with ph type="ftr"', 160, 160, 160, 60, 200),
    ("Placeholder", "ph_sldNum", "Slide Number", "Slide number placeholder",
     'sp with ph type="sldNum"', 160, 160, 160, 60, 200),
    ("Placeholder", "ph_hdr", "Header", "Header text placeholder",
     'sp with ph type="hdr"', 160, 160, 160, 60, 200),
    ("Placeholder", "ph_chart", "Chart PH", "Chart content placeholder",
     'sp with ph type="chart"', 80, 180, 80, 60, 200),
    ("Placeholder", "ph_tbl", "Table PH", "Table content placeholder",
     'sp with ph type="tbl"', 80, 140, 200, 60, 200),
    ("Placeholder", "ph_dgm", "Diagram PH", "Diagram/SmartArt content placeholder",
     'sp with ph type="dgm"', 0, 180, 180, 60, 200),
    ("Placeholder", "ph_media", "Media PH", "Media (video/audio) content placeholder",
     'sp with ph type="media"', 180, 80, 180, 60, 200),
    ("Placeholder", "ph_obj", "Object PH", "Generic object placeholder",
     'sp with ph type="obj"', 200, 140, 0, 60, 200),
    ("Placeholder", "ph_clipArt", "ClipArt PH", "ClipArt content placeholder",
     'sp with ph type="clipArt"', 200, 140, 0, 60, 200),
    ("Placeholder", "ph_pic", "Picture PH", "Picture content placeholder",
     'sp with ph type="pic"', 200, 0, 200, 60, 200),
    ("Placeholder", "ph_other", "Other PH", "Unknown or custom placeholder type",
     'sp with ph type=<other>', 128, 128, 0, 60, 200),

    # --- Auto-shapes ---
    ("Auto-Shape", "shape_rect", "Rectangle",
     "Rectangle, snipped rect, and similar shapes",
     'sp prstGeom prst="rect" etc.', 0, 120, 255, 60, 200),
    ("Auto-Shape", "shape_roundRect", "Rounded Rect",
     "Rounded rectangle shape",
     'sp prstGeom prst="roundRect"', 30, 140, 255, 60, 200),
    ("Auto-Shape", "shape_ellipse", "Ellipse",
     "Circle or oval shape",
     'sp prstGeom prst="ellipse"', 0, 100, 220, 60, 200),
    ("Auto-Shape", "shape_triangle", "Triangle",
     "Triangle shapes (right, isoceles, etc.)",
     'sp prstGeom prst="triangle" etc.', 0, 80, 200, 60, 200),
    ("Auto-Shape", "shape_arrow", "Arrow Shape",
     "Block arrows, curved arrows, U-turn arrows",
     'sp prstGeom prst="rightArrow" etc.', 60, 160, 60, 60, 200),
    ("Auto-Shape", "shape_chevron", "Chevron",
     "Chevrons, pentagons, hexagons, octagons",
     'sp prstGeom prst="chevron" etc.', 80, 180, 80, 60, 200),
    ("Auto-Shape", "shape_callout", "Callout",
     "Callout/speech bubble shapes",
     'sp prstGeom prst="wedgeRectCallout" etc.', 255, 180, 0, 60, 200),
    ("Auto-Shape", "shape_star", "Star",
     "Star shapes, seals, explosions",
     'sp prstGeom prst="star5" etc.', 255, 200, 0, 60, 200),
    ("Auto-Shape", "shape_ribbon", "Ribbon/Banner",
     "Ribbons, banners, waves, scrolls",
     'sp prstGeom prst="ribbon" etc.', 200, 160, 0, 60, 200),
    ("Auto-Shape", "shape_flowchart", "Flowchart",
     "Flowchart process, decision, terminator, etc.",
     'sp prstGeom prst="flowChartProcess" etc.', 100, 100, 200, 60, 200),
    ("Auto-Shape", "shape_action", "Action Button",
     "Interactive action buttons (home, help, etc.)",
     'sp prstGeom prst="actionButtonHome" etc.', 255, 80, 0, 60, 200),
    ("Auto-Shape", "shape_line", "Line",
     "Straight lines and basic connector presets",
     'sp prstGeom prst="line" etc.', 0, 200, 80, 60, 200),
    ("Auto-Shape", "shape_other", "Other Shape",
     "Any preset shape not in the above families",
     'sp prstGeom prst=<other>', 0, 120, 255, 60, 200),

    # --- Text and freeform ---
    ("Text/Freeform", "textbox", "Text Box",
     "Shape with text but no preset or custom geometry",
     "sp with txBody, no prstGeom/custGeom", 0, 160, 220, 60, 200),
    ("Text/Freeform", "freeform", "Freeform",
     "Custom geometry shape with hand-drawn paths",
     "sp with custGeom", 180, 100, 255, 60, 200),

    # --- Connectors ---
    ("Connector", "connector_straight", "Straight Connector",
     "Straight line connecting two shapes",
     'cxnSp prst="straightConnector1"', 0, 200, 80, 60, 200),
    ("Connector", "connector_elbow", "Elbow Connector",
     "Right-angle bent connector",
     'cxnSp prst="bentConnector*"', 0, 180, 120, 60, 200),
    ("Connector", "connector_curved", "Curved Connector",
     "Smooth curved connector",
     'cxnSp prst="curvedConnector*"', 0, 160, 160, 60, 200),
    ("Connector", "connector_other", "Other Connector",
     "Connector with unknown preset",
     "cxnSp with other/no prst", 0, 200, 80, 60, 200),

    # --- Pictures ---
    ("Picture", "pic_raster", "Raster Image",
     "Bitmap image (JPG, PNG, BMP, TIFF, GIF)",
     "pic with blipFill (no SVG extension)", 200, 0, 200, 60, 200),
    ("Picture", "pic_vector", "Vector Image",
     "Vector graphic (SVG, EMF, WMF)",
     "pic with svgBlip extension in blipFill", 160, 0, 220, 60, 200),
    ("Picture", "pic_video", "Video",
     "Video poster frame with linked video file",
     "pic with nvPr/videoFile", 255, 0, 100, 60, 200),
    ("Picture", "pic_audio", "Audio",
     "Audio icon with linked audio file",
     "pic with nvPr/audioFile", 255, 60, 150, 60, 200),
    ("Picture", "pic_other", "Other Picture",
     "Picture not matching raster/vector/video/audio",
     "pic (fallback)", 200, 0, 200, 60, 200),

    # --- Graphic frames ---
    ("Graphic Frame", "table", "Table",
     "Data table with rows, columns, and cells",
     "graphicFrame with URI=.../table", 0, 140, 200, 60, 200),
    ("Graphic Frame", "chart", "Chart",
     "Data chart (bar, pie, line, scatter, etc.)",
     "graphicFrame with URI=.../chart", 80, 180, 80, 60, 200),
    ("Graphic Frame", "smartart_frame", "SmartArt Container",
     "SmartArt diagram container (children flattened separately)",
     "graphicFrame with URI=.../diagram", 0, 180, 180, 60, 200),
    ("Graphic Frame", "ole_object", "OLE Object",
     "Embedded object (Excel, Word, PDF, etc.)",
     "graphicFrame with oleObj element", 200, 140, 0, 60, 200),
    ("Graphic Frame", "equation", "Equation",
     "Mathematical equation",
     "graphicFrame with math URI", 140, 100, 200, 60, 200),
    ("Graphic Frame", "gf_other", "Other Frame",
     "Graphic frame with unknown content type",
     "graphicFrame (fallback)", 200, 200, 0, 60, 200),

    # --- SmartArt children ---
    ("SmartArt Child", "smartart_shape", "SmartArt Shape",
     "Individual shape inside a SmartArt diagram",
     'sp from drawingN.xml (source="smartart")', 0, 180, 180, 60, 200),
    ("SmartArt Child", "smartart_connector", "SmartArt Connector",
     "Connector inside a SmartArt diagram",
     'cxnSp from drawingN.xml (source="smartart")', 0, 160, 160, 60, 200),
    ("SmartArt Child", "smartart_pic", "SmartArt Picture",
     "Picture inside a SmartArt diagram",
     'pic from drawingN.xml (source="smartart")', 160, 0, 180, 60, 200),

    # --- Groups ---
    ("Group", "group", "Group Shape",
     "Container group holding child shapes with a shared transform",
     "grpSp element", 255, 165, 0, 30, 180),

    # --- Other ---
    ("Other", "content_part", "Content Part",
     "External content reference (rare, vendor-specific)",
     "contentPart element", 128, 0, 0, 60, 200),

    # --- Inherited ---
    ("Inherited", "master_element", "Master Element",
     "Any element inherited from the slide master template",
     "Any tag from master spTree", 150, 150, 150, 40, 180),
    ("Inherited", "layout_element", "Layout Element",
     "Any element inherited from the slide layout",
     "Any tag from layout spTree", 140, 100, 180, 40, 180),
]

for i, row_data in enumerate(semantic_data, 2):
    cat, key, name, desc, src, r, g, b, fa, ba = row_data
    hex_c = f"#{r:02X}{g:02X}{b:02X}"
    write_row(ws1, i, [cat, key, name, desc, src, hex_c, r, g, b, fa, ba], rgb=(r, g, b))

set_col_widths(ws1, [16, 22, 20, 55, 45, 10, 5, 5, 5, 10, 12, 8])


# ---------------------------------------------------------------------------
#  Sheet 2: Source Colors
# ---------------------------------------------------------------------------
ws2 = wb.create_sheet("Source Colors")
cols2 = ["Source", "Description", "Color Hex", "R", "G", "B", "Fill Alpha", "Border Alpha", "Swatch"]
write_header(ws2, cols2)

source_data = [
    ("slide", "Content placed directly on the slide by the author",
     0, 120, 255, 60, 200),
    ("master", "Elements inherited from the slide master (logo, footer, background shapes)",
     150, 150, 150, 40, 180),
    ("layout", "Elements inherited from the slide layout (structural placeholders)",
     140, 100, 180, 40, 180),
    ("smartart", "Shapes extracted from SmartArt diagram drawings",
     0, 180, 180, 60, 200),
]

for i, row_data in enumerate(source_data, 2):
    src, desc, r, g, b, fa, ba = row_data
    hex_c = f"#{r:02X}{g:02X}{b:02X}"
    write_row(ws2, i, [src, desc, hex_c, r, g, b, fa, ba], rgb=(r, g, b))

set_col_widths(ws2, [12, 65, 10, 5, 5, 5, 10, 12, 8])


# ---------------------------------------------------------------------------
#  Sheet 3: Element Tags
# ---------------------------------------------------------------------------
ws3 = wb.create_sheet("Element Tags")
cols3 = ["Tag", "Full Name", "Description", "Color Hex", "R", "G", "B", "Fill Alpha", "Border Alpha", "Swatch"]
write_header(ws3, cols3)

tag_data = [
    ("sp", "Shape",
     "Auto-shapes, text boxes, freeforms, placeholders",
     0, 120, 255, 60, 200),
    ("grpSp", "Group Shape",
     "Container holding child shapes with a shared transform",
     255, 165, 0, 40, 180),
    ("cxnSp", "Connector Shape",
     "Line connecting two shapes via connection sites",
     0, 200, 80, 60, 200),
    ("pic", "Picture",
     "Raster/vector image, video poster frame, or audio icon",
     200, 0, 200, 60, 200),
    ("graphicFrame", "Graphic Frame",
     "Container for tables, charts, SmartArt, OLE objects, equations",
     200, 200, 0, 60, 200),
    ("contentPart", "Content Part",
     "Reference to external content (rare, vendor-specific)",
     128, 0, 0, 60, 200),
]

for i, row_data in enumerate(tag_data, 2):
    tag, name, desc, r, g, b, fa, ba = row_data
    hex_c = f"#{r:02X}{g:02X}{b:02X}"
    write_row(ws3, i, [tag, name, desc, hex_c, r, g, b, fa, ba], rgb=(r, g, b))

set_col_widths(ws3, [16, 16, 65, 10, 5, 5, 5, 10, 12, 8])


# ---------------------------------------------------------------------------
#  Sheet 4: Role Colors (Phase 5+)
# ---------------------------------------------------------------------------
ws4 = wb.create_sheet("Role Colors")
cols4 = ["Role", "Description", "Color Hex", "R", "G", "B", "Fill Alpha", "Border Alpha", "Swatch"]
write_header(ws4, cols4)

role_data = [
    ("repeat_unit",
     "Part of a repeating set with a spatial rule. Scalable at N+/N-.",
     0, 150, 255, 60, 200),
    ("anchor",
     "Positioned relative to a specific repeat unit (label, icon, description)",
     255, 140, 0, 60, 200),
    ("link",
     "Bridges two adjacent repeat units (arrow, connector, divider line)",
     0, 200, 80, 60, 200),
    ("dependent",
     "Exists once but adapts when the pattern scales (container, bracket, bar)",
     200, 80, 200, 60, 200),
    ("independent",
     "Fixed position, unchanged regardless of pattern (title, logo, background)",
     160, 160, 160, 60, 200),
    ("unassigned",
     "Not yet classified by detection (pre-Phase 5)",
     80, 80, 80, 30, 180),
]

for i, row_data in enumerate(role_data, 2):
    role, desc, r, g, b, fa, ba = row_data
    hex_c = f"#{r:02X}{g:02X}{b:02X}"
    write_row(ws4, i, [role, desc, hex_c, r, g, b, fa, ba], rgb=(r, g, b))

set_col_widths(ws4, [14, 70, 10, 5, 5, 5, 10, 12, 8])


# ---------------------------------------------------------------------------
#  Sheet 5: Flag Indicators
# ---------------------------------------------------------------------------
ws5 = wb.create_sheet("Flag Indicators")
cols5 = ["Flag", "Description", "Visual Indicator", "Color Hex", "R", "G", "B", "Swatch"]
write_header(ws5, cols5)

flag_data = [
    ("animated", "Element has animation effects assigned",
     "Yellow dot at top-right", 255, 255, 0),
    ("hidden", "Element is marked hidden (cNvPr hidden=1)",
     "Red X overlay", 255, 0, 0),
    ("hyperlink", "Element has a hyperlink (hlinkClick)",
     "Blue underline indicator", 0, 100, 255),
    ("has_text", "Element contains non-empty text content",
     "White T at bottom-left", 255, 255, 255),
    ("has_media", "Element has audio/video media attached",
     "Pink play triangle", 255, 0, 150),
    ("rotated", "Element has non-zero rotation",
     "Orange arc at top-left corner", 255, 165, 0),
    ("flipped", "Element is flipped horizontally or vertically",
     "Orange H/V arrow indicator", 255, 165, 0),
    ("no_fill", "Shape has explicit noFill (transparent)",
     "Ghost-style low opacity fill", 200, 200, 200),
]

for i, row_data in enumerate(flag_data, 2):
    flag, desc, visual, r, g, b = row_data
    hex_c = f"#{r:02X}{g:02X}{b:02X}"
    write_row(ws5, i, [flag, desc, visual, hex_c, r, g, b], rgb=(r, g, b))

set_col_widths(ws5, [14, 50, 35, 10, 5, 5, 5, 8])


# ---------------------------------------------------------------------------
#  Sheet 6: Preset Families
# ---------------------------------------------------------------------------
ws6 = wb.create_sheet("Preset Families")
cols6 = ["Semantic Type", "Preset Names"]
write_header(ws6, cols6)

preset_families = [
    ("shape_rect",
     "rect, snip1Rect, snip2DiagRect, snip2SameRect, snipRoundRect, "
     "round1Rect, round2DiagRect, round2SameRect"),
    ("shape_roundRect", "roundRect"),
    ("shape_ellipse", "ellipse"),
    ("shape_triangle", "triangle, rtTriangle, isoTriangle"),
    ("shape_arrow",
     "rightArrow, leftArrow, upArrow, downArrow, leftRightArrow, "
     "upDownArrow, quadArrow, bentArrow, uturnArrow, curvedRightArrow, "
     "curvedLeftArrow, curvedUpArrow, curvedDownArrow, "
     "stripedRightArrow, notchedRightArrow, circularArrow, "
     "swooshArrow, leftUpArrow, bentUpArrow, leftRightUpArrow"),
    ("shape_chevron", "chevron, homePlate, pentagon, hexagon, octagon"),
    ("shape_callout",
     "wedgeRoundRectCallout, wedgeRectCallout, wedgeEllipseCallout, "
     "cloudCallout, borderCallout1-3, accentCallout1-3, callout1-3, "
     "accentBorderCallout1-3"),
    ("shape_star",
     "star4, star5, star6, star7, star8, star10, star12, star16, "
     "star24, star32, irregularSeal1, irregularSeal2, explosion1, explosion2"),
    ("shape_ribbon",
     "ribbon, ribbon2, ellipseRibbon, ellipseRibbon2, wave, doubleWave, "
     "horizontalScroll, verticalScroll"),
    ("shape_flowchart",
     "flowChartProcess, flowChartDecision, flowChartInputOutput, "
     "flowChartPredefinedProcess, flowChartInternalStorage, "
     "flowChartDocument, flowChartMultidocument, flowChartTerminator, "
     "flowChartPreparation, flowChartManualInput, "
     "flowChartManualOperation, flowChartConnector, "
     "flowChartOffpageConnector, +14 more"),
    ("shape_action",
     "actionButtonBlank, actionButtonHome, actionButtonHelp, "
     "actionButtonInformation, actionButtonBackPrevious, "
     "actionButtonForwardNext, actionButtonBeginning, actionButtonEnd, "
     "actionButtonReturn, actionButtonDocument, actionButtonSound, "
     "actionButtonMovie"),
    ("shape_line",
     "line, straightConnector1, bentConnector2-5, curvedConnector2-5"),
    ("connector_straight", "straightConnector1, line"),
    ("connector_elbow", "bentConnector2, bentConnector3, bentConnector4, bentConnector5"),
    ("connector_curved", "curvedConnector2, curvedConnector3, curvedConnector4, curvedConnector5"),
]

for i, (sem_type, presets) in enumerate(preset_families, 2):
    write_row(ws6, i, [sem_type, presets])

ws6.column_dimensions["A"].width = 22
ws6.column_dimensions["B"].width = 120


# ---------------------------------------------------------------------------
#  Save
# ---------------------------------------------------------------------------
out_path = r"D:\Infotrain\Upload\overlay_color_taxonomy.xlsx"
wb.save(out_path)
print(f"Saved to {out_path}")
print(f"Sheets: {wb.sheetnames}")
print(f"Semantic types: {len(semantic_data)} rows")
