"""Reconstruct a PPTX slide from genome data only.

Takes a PPTX, extracts the genome, then rebuilds every element from
genome fields (never touches xml_element). Outputs the reconstructed
PPTX for visual comparison with the original.

Usage:
    python scripts/reconstruct_from_genome.py D:/path/to/file.pptx
"""

import io
import os
import sys
import zipfile
from copy import deepcopy
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lxml import etree

from detect.ingest import ingest_slide
from detect.flatten import flatten_slide
from detect.genome import extract_genome

_OUT_DIR = r"D:\Infotrain\Upload\verify_output"

# OOXML namespaces
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

NSMAP = {"a": NS_A, "p": NS_P, "r": NS_R}


# ---------------------------------------------------------------------------
#  Color building
# ---------------------------------------------------------------------------

def _build_color_el(color_ref, parent):
    """Build a color XML element from a ColorRef."""
    if color_ref is None:
        return

    if color_ref.raw_type == "srgbClr":
        cel = etree.SubElement(parent, f"{{{NS_A}}}srgbClr",
                               val=color_ref.raw_value)
    elif color_ref.raw_type == "schemeClr":
        cel = etree.SubElement(parent, f"{{{NS_A}}}schemeClr",
                               val=color_ref.raw_value)
    elif color_ref.raw_type == "sysClr":
        cel = etree.SubElement(parent, f"{{{NS_A}}}sysClr",
                               val=color_ref.raw_value)
        if color_ref.resolved_hex:
            cel.set("lastClr", color_ref.resolved_hex.lstrip("#"))
    elif color_ref.raw_type == "prstClr":
        cel = etree.SubElement(parent, f"{{{NS_A}}}prstClr",
                               val=color_ref.raw_value)
    else:
        # Fallback to srgb using resolved hex
        hex_val = (color_ref.resolved_hex or "#000000").lstrip("#")
        cel = etree.SubElement(parent, f"{{{NS_A}}}srgbClr", val=hex_val)

    # Modifiers
    for mod in (color_ref.modifiers or []):
        mod_el = etree.SubElement(cel, f"{{{NS_A}}}{mod['type']}")
        if "val" in mod:
            mod_el.set("val", str(mod["val"]))


# ---------------------------------------------------------------------------
#  Fill building
# ---------------------------------------------------------------------------

def _build_fill(fill, sp_pr):
    """Build fill XML from FillInfo."""
    if fill.fill_type == "none":
        etree.SubElement(sp_pr, f"{{{NS_A}}}noFill")

    elif fill.fill_type == "solid":
        sf = etree.SubElement(sp_pr, f"{{{NS_A}}}solidFill")
        _build_color_el(fill.color, sf)

    elif fill.fill_type == "gradient":
        gf = etree.SubElement(sp_pr, f"{{{NS_A}}}gradFill")
        if fill.gradient_rotate_with_shape is not None:
            gf.set("rotWithShape", "1" if fill.gradient_rotate_with_shape else "0")
        if fill.gradient_flip:
            gf.set("flip", fill.gradient_flip)

        if fill.gradient_stops:
            gs_lst = etree.SubElement(gf, f"{{{NS_A}}}gsLst")
            for stop in fill.gradient_stops:
                gs = etree.SubElement(gs_lst, f"{{{NS_A}}}gs")
                if stop.get("position") is not None:
                    gs.set("pos", str(stop["position"]))
                if stop.get("color"):
                    _build_color_el(stop["color"], gs)

        if fill.gradient_type == "linear" and fill.gradient_angle is not None:
            lin = etree.SubElement(gf, f"{{{NS_A}}}lin")
            lin.set("ang", str(int(fill.gradient_angle * 60000)))

        elif fill.gradient_type == "path" and fill.gradient_path_type:
            path = etree.SubElement(gf, f"{{{NS_A}}}path")
            path.set("path", fill.gradient_path_type)
            if fill.gradient_tile_rect:
                fr = etree.SubElement(path, f"{{{NS_A}}}fillToRect")
                for k, v in fill.gradient_tile_rect.items():
                    fr.set(k, str(v))

    elif fill.fill_type == "pattern":
        pf = etree.SubElement(sp_pr, f"{{{NS_A}}}pattFill")
        if fill.pattern_preset:
            pf.set("prst", fill.pattern_preset)
        if fill.pattern_fg_color:
            fg = etree.SubElement(pf, f"{{{NS_A}}}fgClr")
            _build_color_el(fill.pattern_fg_color, fg)
        if fill.pattern_bg_color:
            bg = etree.SubElement(pf, f"{{{NS_A}}}bgClr")
            _build_color_el(fill.pattern_bg_color, bg)

    elif fill.fill_type == "picture":
        bf = etree.SubElement(sp_pr, f"{{{NS_A}}}blipFill")
        if fill.blip_rId:
            blip = etree.SubElement(bf, f"{{{NS_A}}}blip")
            blip.set(f"{{{NS_R}}}embed", fill.blip_rId)
            if fill.blip_compression:
                blip.set("cstate", fill.blip_compression)
        if fill.stretch_fill_rect is not None:
            stretch = etree.SubElement(bf, f"{{{NS_A}}}stretch")
            fr = etree.SubElement(stretch, f"{{{NS_A}}}fillRect")

    elif fill.fill_type == "group":
        etree.SubElement(sp_pr, f"{{{NS_A}}}grpFill")


# ---------------------------------------------------------------------------
#  Outline building
# ---------------------------------------------------------------------------

def _build_outline(outline, sp_pr):
    """Build outline XML from OutlineInfo."""
    if not outline.has_outline:
        return

    ln = etree.SubElement(sp_pr, f"{{{NS_A}}}ln")
    if outline.width is not None:
        ln.set("w", str(outline.width))
    if outline.cap:
        ln.set("cap", outline.cap)
    if outline.compound:
        ln.set("cmpd", outline.compound)

    if outline.no_fill:
        etree.SubElement(ln, f"{{{NS_A}}}noFill")
    elif outline.color:
        sf = etree.SubElement(ln, f"{{{NS_A}}}solidFill")
        _build_color_el(outline.color, sf)

    if outline.dash:
        etree.SubElement(ln, f"{{{NS_A}}}prstDash", val=outline.dash)

    if outline.join == "round":
        etree.SubElement(ln, f"{{{NS_A}}}round")
    elif outline.join == "bevel":
        etree.SubElement(ln, f"{{{NS_A}}}bevel")
    elif outline.join == "miter":
        miter = etree.SubElement(ln, f"{{{NS_A}}}miter")
        if outline.miter_limit:
            miter.set("lim", str(outline.miter_limit))

    if outline.head_end and outline.head_end.get("type", "none") != "none":
        etree.SubElement(ln, f"{{{NS_A}}}headEnd", **outline.head_end)
    if outline.tail_end and outline.tail_end.get("type", "none") != "none":
        etree.SubElement(ln, f"{{{NS_A}}}tailEnd", **outline.tail_end)


# ---------------------------------------------------------------------------
#  Effects building
# ---------------------------------------------------------------------------

def _build_effects(effects, sp_pr):
    """Build effects XML from EffectsInfo."""
    has_effects = any([
        effects.outer_shadow, effects.inner_shadow, effects.glow,
        effects.soft_edge, effects.reflection,
    ])
    if not has_effects and not effects.camera and not effects.shape_3d:
        return

    if has_effects:
        el = etree.SubElement(sp_pr, f"{{{NS_A}}}effectLst")
        if effects.outer_shadow:
            _build_shadow(effects.outer_shadow, el, "outerShdw")
        if effects.inner_shadow:
            _build_shadow(effects.inner_shadow, el, "innerShdw")
        if effects.glow:
            _build_dict_element(effects.glow, el, "glow")
        if effects.soft_edge:
            _build_dict_element(effects.soft_edge, el, "softEdge")
        if effects.reflection:
            _build_dict_element(effects.reflection, el, "reflection")

    if effects.camera or effects.light_rig:
        scene = etree.SubElement(sp_pr, f"{{{NS_A}}}scene3d")
        if effects.camera:
            _build_dict_element(effects.camera, scene, "camera")
        if effects.light_rig:
            _build_dict_element(effects.light_rig, scene, "lightRig")

    if effects.shape_3d:
        _build_dict_element(effects.shape_3d, sp_pr, "sp3d")


def _build_shadow(shadow_dict, parent, tag):
    """Build shadow element from dict."""
    attrs = {k: str(v) for k, v in shadow_dict.items()
             if k != "color" and not isinstance(v, dict)}
    el = etree.SubElement(parent, f"{{{NS_A}}}{tag}", **attrs)
    if "color" in shadow_dict:
        c = shadow_dict["color"]
        if "resolved_hex" in c:
            raw_type = c.get("raw_type", "srgbClr")
            raw_val = c.get("raw_value", c["resolved_hex"].lstrip("#"))
            from detect.types import ColorRef
            cref = ColorRef(
                raw_type=raw_type, raw_value=raw_val,
                modifiers=c.get("modifiers", []),
                resolved_hex=c.get("resolved_hex"),
            )
            _build_color_el(cref, el)


def _build_dict_element(d, parent, tag):
    """Build a generic element from a dict of attributes."""
    attrs = {}
    children = {}
    for k, v in d.items():
        if isinstance(v, dict):
            children[k] = v
        elif isinstance(v, bool):
            attrs[k] = "1" if v else "0"
        else:
            attrs[k] = str(v)
    el = etree.SubElement(parent, f"{{{NS_A}}}{tag}", **attrs)
    for ck, cv in children.items():
        _build_dict_element(cv, el, ck)


# ---------------------------------------------------------------------------
#  Style references building
# ---------------------------------------------------------------------------

def _build_style_refs(style_refs, sp):
    """Build style element from style_refs dict."""
    if not style_refs:
        return
    style = etree.SubElement(sp, f"{{{NS_P}}}style")
    for ref_name in ["lnRef", "fillRef", "effectRef", "fontRef"]:
        ref_data = style_refs.get(ref_name)
        if ref_data is None:
            continue
        ref_el = etree.SubElement(style, f"{{{NS_A}}}{ref_name}")
        if ref_data.get("idx") is not None:
            ref_el.set("idx", str(ref_data["idx"]))
        c = ref_data.get("color")
        if c and c.get("resolved_hex"):
            from detect.types import ColorRef
            cref = ColorRef(
                raw_type=c.get("raw_type", "srgbClr"),
                raw_value=c.get("raw_value", c["resolved_hex"].lstrip("#")),
            )
            _build_color_el(cref, ref_el)


# ---------------------------------------------------------------------------
#  Text body building
# ---------------------------------------------------------------------------

def _build_text(text_info, sp):
    """Build txBody from TextInfo."""
    if not text_info.paragraphs:
        return

    tx_body = etree.SubElement(sp, f"{{{NS_P}}}txBody")

    # bodyPr
    body_pr = etree.SubElement(tx_body, f"{{{NS_A}}}bodyPr")
    if text_info.anchor:
        body_pr.set("anchor", text_info.anchor)
    if text_info.anchor_ctr is not None:
        body_pr.set("anchorCtr", "1" if text_info.anchor_ctr else "0")
    if text_info.vertical:
        body_pr.set("vert", text_info.vertical)
    if text_info.wrap:
        body_pr.set("wrap", text_info.wrap)
    if text_info.insets:
        l, t, r, b = text_info.insets
        body_pr.set("lIns", str(l))
        body_pr.set("tIns", str(t))
        body_pr.set("rIns", str(r))
        body_pr.set("bIns", str(b))
    if text_info.vert_overflow:
        body_pr.set("vertOverflow", text_info.vert_overflow)
    if text_info.horz_overflow:
        body_pr.set("horzOverflow", text_info.horz_overflow)
    if text_info.num_col:
        body_pr.set("numCol", str(text_info.num_col))

    # Autofit
    if text_info.autofit == "spAutoFit":
        etree.SubElement(body_pr, f"{{{NS_A}}}spAutoFit")
    elif text_info.autofit == "noAutofit":
        etree.SubElement(body_pr, f"{{{NS_A}}}noAutofit")
    elif text_info.autofit == "normAutofit":
        na = etree.SubElement(body_pr, f"{{{NS_A}}}normAutofit")
        if text_info.autofit_font_scale:
            na.set("fontScale", str(text_info.autofit_font_scale))
        if text_info.autofit_ln_spc_reduction:
            na.set("lnSpcReduction", str(text_info.autofit_ln_spc_reduction))

    # Text warp
    if text_info.preset_warp:
        warp = etree.SubElement(body_pr, f"{{{NS_A}}}prstTxWarp",
                                prst=text_info.preset_warp)
        etree.SubElement(warp, f"{{{NS_A}}}avLst")

    # lstStyle (required but empty)
    etree.SubElement(tx_body, f"{{{NS_A}}}lstStyle")

    # Paragraphs
    for para in text_info.paragraphs:
        p_el = etree.SubElement(tx_body, f"{{{NS_A}}}p")
        _build_paragraph(para, p_el)


def _build_paragraph(para, p_el):
    """Build paragraph XML."""
    # pPr
    has_ppr = any([
        para.alignment, para.level is not None, para.indent,
        para.margin_left, para.line_spacing, para.space_before,
        para.space_after, para.bullet,
    ])
    if has_ppr:
        pPr = etree.SubElement(p_el, f"{{{NS_A}}}pPr")
        if para.alignment:
            pPr.set("algn", para.alignment)
        if para.level is not None:
            pPr.set("lvl", str(para.level))
        if para.indent is not None:
            pPr.set("indent", str(para.indent))
        if para.margin_left is not None:
            pPr.set("marL", str(para.margin_left))
        if para.margin_right is not None:
            pPr.set("marR", str(para.margin_right))

        if para.line_spacing:
            lnSpc = etree.SubElement(pPr, f"{{{NS_A}}}lnSpc")
            _build_spacing(para.line_spacing, lnSpc)
        if para.space_before:
            spcBef = etree.SubElement(pPr, f"{{{NS_A}}}spcBef")
            _build_spacing(para.space_before, spcBef)
        if para.space_after:
            spcAft = etree.SubElement(pPr, f"{{{NS_A}}}spcAft")
            _build_spacing(para.space_after, spcAft)

        if para.bullet:
            _build_bullet(para.bullet, pPr)

    # Runs
    for run in para.runs:
        if run.is_field:
            _build_field(run, p_el)
        elif run.text == '\n':
            etree.SubElement(p_el, f"{{{NS_A}}}br")
        else:
            _build_run(run, p_el)

    # endParaRPr (PowerPoint expects this)
    etree.SubElement(p_el, f"{{{NS_A}}}endParaRPr", lang="en-US")


def _build_spacing(spacing, parent):
    if spacing.get("type") == "pct":
        etree.SubElement(parent, f"{{{NS_A}}}spcPct",
                         val=str(spacing.get("val", 100000)))
    elif spacing.get("type") == "pts":
        etree.SubElement(parent, f"{{{NS_A}}}spcPts",
                         val=str(spacing.get("val", 0)))


def _build_bullet(bullet, pPr):
    if bullet.font:
        etree.SubElement(pPr, f"{{{NS_A}}}buFont", typeface=bullet.font)
    if bullet.size_pct:
        etree.SubElement(pPr, f"{{{NS_A}}}buSzPct",
                         val=str(bullet.size_pct))
    if bullet.color:
        bc = etree.SubElement(pPr, f"{{{NS_A}}}buClr")
        _build_color_el(bullet.color, bc)

    if bullet.bullet_type == "none":
        etree.SubElement(pPr, f"{{{NS_A}}}buNone")
    elif bullet.bullet_type == "char" and bullet.char:
        etree.SubElement(pPr, f"{{{NS_A}}}buChar", char=bullet.char)
    elif bullet.bullet_type == "autoNum":
        attrs = {}
        if bullet.auto_num_type:
            attrs["type"] = bullet.auto_num_type
        if bullet.start_at is not None:
            attrs["startAt"] = str(bullet.start_at)
        etree.SubElement(pPr, f"{{{NS_A}}}buAutoNum", **attrs)


def _build_run(run, p_el):
    r_el = etree.SubElement(p_el, f"{{{NS_A}}}r")

    # rPr
    has_rpr = any([
        run.latin_font, run.size, run.bold is not None,
        run.italic is not None, run.underline, run.color,
        run.strike, run.cap, run.baseline, run.spacing, run.kern,
        run.lang,
    ])
    if has_rpr:
        rPr = etree.SubElement(r_el, f"{{{NS_A}}}rPr")
        if run.lang:
            rPr.set("lang", run.lang)
        if run.alt_lang:
            rPr.set("altLang", run.alt_lang)
        if run.size is not None:
            rPr.set("sz", str(run.size))
        if run.bold is not None:
            rPr.set("b", "1" if run.bold else "0")
        if run.italic is not None:
            rPr.set("i", "1" if run.italic else "0")
        if run.underline:
            rPr.set("u", run.underline)
        if run.strike:
            rPr.set("strike", run.strike)
        if run.cap:
            rPr.set("cap", run.cap)
        if run.baseline is not None:
            rPr.set("baseline", str(run.baseline))
        if run.spacing is not None:
            rPr.set("spc", str(run.spacing))
        if run.kern is not None:
            rPr.set("kern", str(run.kern))

        if run.color:
            sf = etree.SubElement(rPr, f"{{{NS_A}}}solidFill")
            _build_color_el(run.color, sf)

        if run.latin_font:
            etree.SubElement(rPr, f"{{{NS_A}}}latin", typeface=run.latin_font)
        if run.ea_font:
            etree.SubElement(rPr, f"{{{NS_A}}}ea", typeface=run.ea_font)
        if run.cs_font:
            etree.SubElement(rPr, f"{{{NS_A}}}cs", typeface=run.cs_font)

    t_el = etree.SubElement(r_el, f"{{{NS_A}}}t")
    t_el.text = run.text
    # Preserve whitespace
    if run.text and (run.text[0] == ' ' or run.text[-1] == ' '):
        t_el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def _build_field(run, p_el):
    import uuid
    fld = etree.SubElement(p_el, f"{{{NS_A}}}fld")
    fld.set("type", run.field_type or "slidenum")
    fld.set("id", "{" + str(uuid.uuid4()) + "}")
    t_el = etree.SubElement(fld, f"{{{NS_A}}}t")
    t_el.text = run.text


# ---------------------------------------------------------------------------
#  Geometry building
# ---------------------------------------------------------------------------

def _build_geometry(ge, sp_pr):
    """Build geometry XML from genome data."""
    if ge.preset:
        prst_geom = etree.SubElement(sp_pr, f"{{{NS_A}}}prstGeom",
                                     prst=ge.preset)
        av_lst = etree.SubElement(prst_geom, f"{{{NS_A}}}avLst")
        if ge.adj_values:
            for av in ge.adj_values:
                gd = etree.SubElement(av_lst, f"{{{NS_A}}}gd")
                gd.set("name", av.get("name", ""))
                gd.set("fmla", av.get("fmla", ""))

    elif ge.custom_geometry:
        cust_geom = etree.SubElement(sp_pr, f"{{{NS_A}}}custGeom")

        # Guides
        gd_lst = etree.SubElement(cust_geom, f"{{{NS_A}}}gdLst")
        for gd_data in ge.custom_geometry.get("guides", []):
            gd = etree.SubElement(gd_lst, f"{{{NS_A}}}gd")
            gd.set("name", gd_data.get("name", ""))
            gd.set("fmla", gd_data.get("fmla", ""))

        # ahLst (Gap 11)
        ah_lst = etree.SubElement(cust_geom, f"{{{NS_A}}}ahLst")
        for ah_data in ge.custom_geometry.get("adjust_handles", []):
            ah_type = ah_data.get("type", "xy")
            ah_tag = "ahXY" if ah_type == "xy" else "ahPolar"
            ah_attrs = {k: v for k, v in ah_data.items()
                        if k not in ("type", "pos_x", "pos_y")}
            ah_el = etree.SubElement(ah_lst, f"{{{NS_A}}}{ah_tag}", **ah_attrs)
            if "pos_x" in ah_data:
                pos = etree.SubElement(ah_el, f"{{{NS_A}}}pos")
                pos.set("x", str(ah_data["pos_x"]))
                pos.set("y", str(ah_data.get("pos_y", "0")))

        # cxnLst (Gap 9)
        cxn_lst = etree.SubElement(cust_geom, f"{{{NS_A}}}cxnLst")
        for site in ge.custom_geometry.get("cxn_sites", []):
            cxn_el = etree.SubElement(cxn_lst, f"{{{NS_A}}}cxn")
            cxn_el.set("ang", str(site.get("ang", "0")))
            if "pos_x" in site:
                pos = etree.SubElement(cxn_el, f"{{{NS_A}}}pos")
                pos.set("x", str(site["pos_x"]))
                pos.set("y", str(site.get("pos_y", "0")))

        # Text rect (Gap 10)
        text_rect = ge.custom_geometry.get("text_rect", {})
        etree.SubElement(cust_geom, f"{{{NS_A}}}rect",
                         l=text_rect.get("l", "l"),
                         t=text_rect.get("t", "t"),
                         r=text_rect.get("r", "r"),
                         b=text_rect.get("b", "b"))

        # Paths
        path_lst = etree.SubElement(cust_geom, f"{{{NS_A}}}pathLst")
        for path_data in ge.custom_geometry.get("paths", []):
            path_el = etree.SubElement(path_lst, f"{{{NS_A}}}path")
            if path_data.get("w") is not None:
                path_el.set("w", str(path_data["w"]))
            if path_data.get("h") is not None:
                path_el.set("h", str(path_data["h"]))

            for cmd in path_data.get("commands", []):
                cmd_type = cmd["type"]
                if cmd_type in ("moveTo", "lnTo"):
                    cmd_el = etree.SubElement(path_lst if False else path_el,
                                              f"{{{NS_A}}}{cmd_type}")
                    pt = etree.SubElement(cmd_el, f"{{{NS_A}}}pt")
                    pt.set("x", str(cmd.get("x", "0")))
                    pt.set("y", str(cmd.get("y", "0")))

                elif cmd_type in ("cubicBezTo", "quadBezTo"):
                    cmd_el = etree.SubElement(path_el,
                                              f"{{{NS_A}}}{cmd_type}")
                    for pt_data in cmd.get("points", []):
                        pt = etree.SubElement(cmd_el, f"{{{NS_A}}}pt")
                        pt.set("x", str(pt_data.get("x", "0")))
                        pt.set("y", str(pt_data.get("y", "0")))

                elif cmd_type == "arcTo":
                    cmd_el = etree.SubElement(path_el, f"{{{NS_A}}}arcTo")
                    cmd_el.set("wR", str(cmd.get("wR", "0")))
                    cmd_el.set("hR", str(cmd.get("hR", "0")))
                    cmd_el.set("stAng", str(cmd.get("stAng", "0")))
                    cmd_el.set("swAng", str(cmd.get("swAng", "0")))

                elif cmd_type == "close":
                    etree.SubElement(path_el, f"{{{NS_A}}}close")


# ---------------------------------------------------------------------------
#  Element builders (one per tag type)
# ---------------------------------------------------------------------------

def _build_sp(ge):
    """Build an sp element from genome data."""
    sp = etree.Element(f"{{{NS_P}}}sp")

    # nvSpPr
    nv_sp_pr = etree.SubElement(sp, f"{{{NS_P}}}nvSpPr")
    cnv_pr = etree.SubElement(nv_sp_pr, f"{{{NS_P}}}cNvPr")
    cnv_pr.set("id", ge.shape_id or "1")
    cnv_pr.set("name", ge.shape_name or "")
    if ge.description:
        cnv_pr.set("descr", ge.description)
    if ge.hidden:
        cnv_pr.set("hidden", "1")
    for link in ge.hyperlinks:
        link_tag = "hlinkClick" if link.get("type") == "click" else "hlinkHover"
        link_el = etree.SubElement(cnv_pr, f"{{{NS_A}}}{link_tag}")
        if link.get("id"):
            link_el.set(f"{{{NS_R}}}id", link["id"])

    cnv_sp_pr = etree.SubElement(nv_sp_pr, f"{{{NS_P}}}cNvSpPr")
    if ge.is_textbox:
        cnv_sp_pr.set("txBox", "1")
    if ge.lock_flags:
        locks = etree.SubElement(cnv_sp_pr, f"{{{NS_A}}}spLocks")
        for k, v in ge.lock_flags.items():
            if v:
                locks.set(k, "1")

    nv_pr = etree.SubElement(nv_sp_pr, f"{{{NS_P}}}nvPr")

    # Placeholder
    if ge.placeholder:
        ph = etree.SubElement(nv_pr, f"{{{NS_P}}}ph")
        if ge.placeholder.get("type"):
            ph.set("type", ge.placeholder["type"])
        if ge.placeholder.get("idx"):
            ph.set("idx", ge.placeholder["idx"])
        if ge.placeholder.get("orient"):
            ph.set("orient", ge.placeholder["orient"])
        if ge.placeholder.get("sz"):
            ph.set("sz", ge.placeholder["sz"])

    # spPr
    sp_pr = etree.SubElement(sp, f"{{{NS_P}}}spPr")
    _build_xfrm(ge, sp_pr)
    _build_geometry(ge, sp_pr)
    _build_fill(ge.fill, sp_pr)
    _build_outline(ge.outline, sp_pr)
    _build_effects(ge.effects, sp_pr)

    # Style
    _build_style_refs(ge.style_refs, sp)

    # Text
    _build_text(ge.text, sp)

    return sp


def _build_cxn_sp(ge):
    """Build a cxnSp element from genome data."""
    cxn = etree.Element(f"{{{NS_P}}}cxnSp")

    nv = etree.SubElement(cxn, f"{{{NS_P}}}nvCxnSpPr")
    cnv_pr = etree.SubElement(nv, f"{{{NS_P}}}cNvPr")
    cnv_pr.set("id", ge.shape_id or "1")
    cnv_pr.set("name", ge.shape_name or "")

    cnv_cxn = etree.SubElement(nv, f"{{{NS_P}}}cNvCxnSpPr")
    if ge.connector:
        if ge.connector.get("start_id"):
            st = etree.SubElement(cnv_cxn, f"{{{NS_A}}}stCxn")
            st.set("id", ge.connector["start_id"])
            if ge.connector.get("start_idx") is not None:
                st.set("idx", str(ge.connector["start_idx"]))
        if ge.connector.get("end_id"):
            end = etree.SubElement(cnv_cxn, f"{{{NS_A}}}endCxn")
            end.set("id", ge.connector["end_id"])
            if ge.connector.get("end_idx") is not None:
                end.set("idx", str(ge.connector["end_idx"]))

    etree.SubElement(nv, f"{{{NS_P}}}nvPr")

    sp_pr = etree.SubElement(cxn, f"{{{NS_P}}}spPr")
    _build_xfrm(ge, sp_pr)
    _build_geometry(ge, sp_pr)
    _build_fill(ge.fill, sp_pr)
    _build_outline(ge.outline, sp_pr)

    _build_style_refs(ge.style_refs, cxn)

    return cxn


def _build_pic(ge):
    """Build a pic element from genome data."""
    pic = etree.Element(f"{{{NS_P}}}pic")

    nv = etree.SubElement(pic, f"{{{NS_P}}}nvPicPr")
    cnv_pr = etree.SubElement(nv, f"{{{NS_P}}}cNvPr")
    cnv_pr.set("id", ge.shape_id or "1")
    cnv_pr.set("name", ge.shape_name or "")

    cnv_pic = etree.SubElement(nv, f"{{{NS_P}}}cNvPicPr")
    if ge.lock_flags:
        locks = etree.SubElement(cnv_pic, f"{{{NS_A}}}picLocks")
        for k, v in ge.lock_flags.items():
            if v:
                locks.set(k, "1")

    etree.SubElement(nv, f"{{{NS_P}}}nvPr")

    # blipFill
    bf = etree.SubElement(pic, f"{{{NS_P}}}blipFill")
    if ge.picture and ge.picture.get("blip_embed_rId"):
        blip = etree.SubElement(bf, f"{{{NS_A}}}blip")
        blip.set(f"{{{NS_R}}}embed", ge.picture["blip_embed_rId"])
        if ge.picture.get("compression"):
            blip.set("cstate", ge.picture["compression"])

    stretch = etree.SubElement(bf, f"{{{NS_A}}}stretch")
    etree.SubElement(stretch, f"{{{NS_A}}}fillRect")

    # spPr
    sp_pr = etree.SubElement(pic, f"{{{NS_P}}}spPr")
    _build_xfrm(ge, sp_pr)
    if ge.preset:
        _build_geometry(ge, sp_pr)
    else:
        prst = etree.SubElement(sp_pr, f"{{{NS_A}}}prstGeom", prst="rect")
        etree.SubElement(prst, f"{{{NS_A}}}avLst")

    return pic


def _build_grp_sp_open(ge):
    """Build a grpSp opening element. Children added separately.

    Uses group_xfrm (Gap 4) when available for proper coordinate space
    mapping, falling back to bbox-based identity mapping.
    """
    grp = etree.Element(f"{{{NS_P}}}grpSp")

    nv = etree.SubElement(grp, f"{{{NS_P}}}nvGrpSpPr")
    cnv_pr = etree.SubElement(nv, f"{{{NS_P}}}cNvPr")
    cnv_pr.set("id", ge.shape_id or "1")
    cnv_pr.set("name", ge.shape_name or "")
    etree.SubElement(nv, f"{{{NS_P}}}cNvGrpSpPr")
    etree.SubElement(nv, f"{{{NS_P}}}nvPr")

    grp_sp_pr = etree.SubElement(grp, f"{{{NS_P}}}grpSpPr")
    xfrm = etree.SubElement(grp_sp_pr, f"{{{NS_A}}}xfrm")

    gx = ge.group_xfrm if hasattr(ge, 'group_xfrm') and ge.group_xfrm else None

    if gx:
        # Use actual group transform data (Gap 4)
        if gx.get('rotation', 0) != 0:
            xfrm.set("rot", str(int(gx['rotation'] * 60000)))
        if gx.get('flip_h', False):
            xfrm.set("flipH", "1")
        if gx.get('flip_v', False):
            xfrm.set("flipV", "1")

        # Use local_bbox for group's position in parent space
        bbox = ge.local_bbox if hasattr(ge, 'local_bbox') and ge.local_bbox else ge.bbox
        off = etree.SubElement(xfrm, f"{{{NS_A}}}off")
        off.set("x", str(bbox.x))
        off.set("y", str(bbox.y))
        ext = etree.SubElement(xfrm, f"{{{NS_A}}}ext")
        ext.set("cx", str(bbox.cx))
        ext.set("cy", str(bbox.cy))

        ch_off = etree.SubElement(xfrm, f"{{{NS_A}}}chOff")
        ch_off.set("x", str(gx.get('ch_off_x', 0)))
        ch_off.set("y", str(gx.get('ch_off_y', 0)))
        ch_ext = etree.SubElement(xfrm, f"{{{NS_A}}}chExt")
        ch_ext.set("cx", str(gx.get('ch_ext_cx', bbox.cx)))
        ch_ext.set("cy", str(gx.get('ch_ext_cy', bbox.cy)))
    else:
        # Fallback: identity mapping
        if ge.rotation != 0:
            xfrm.set("rot", str(int(ge.rotation * 60000)))
        if ge.flip_h:
            xfrm.set("flipH", "1")
        if ge.flip_v:
            xfrm.set("flipV", "1")
        off = etree.SubElement(xfrm, f"{{{NS_A}}}off")
        off.set("x", str(ge.bbox.x))
        off.set("y", str(ge.bbox.y))
        ext = etree.SubElement(xfrm, f"{{{NS_A}}}ext")
        ext.set("cx", str(ge.bbox.cx))
        ext.set("cy", str(ge.bbox.cy))
        ch_off = etree.SubElement(xfrm, f"{{{NS_A}}}chOff")
        ch_off.set("x", str(ge.bbox.x))
        ch_off.set("y", str(ge.bbox.y))
        ch_ext = etree.SubElement(xfrm, f"{{{NS_A}}}chExt")
        ch_ext.set("cx", str(ge.bbox.cx))
        ch_ext.set("cy", str(ge.bbox.cy))

    return grp


def _build_xfrm(ge, sp_pr):
    """Build the xfrm element for a leaf shape.

    Uses local_bbox (pre-composition coordinates) when available,
    falling back to slide-space bbox for ungrouped elements.
    """
    xfrm = etree.SubElement(sp_pr, f"{{{NS_A}}}xfrm")

    # Use local rotation/flip when available (Gap 2-3)
    rot = ge.local_rotation if hasattr(ge, 'local_rotation') and ge.local_rotation != 0 else 0
    flip_h = ge.local_flip_h if hasattr(ge, 'local_flip_h') else ge.flip_h
    flip_v = ge.local_flip_v if hasattr(ge, 'local_flip_v') else ge.flip_v

    if rot != 0:
        xfrm.set("rot", str(int(rot * 60000)))
    if flip_h:
        xfrm.set("flipH", "1")
    if flip_v:
        xfrm.set("flipV", "1")

    # Use local_bbox (Gap 1) when available
    bbox = ge.local_bbox if hasattr(ge, 'local_bbox') and ge.local_bbox else ge.bbox
    off = etree.SubElement(xfrm, f"{{{NS_A}}}off")
    off.set("x", str(bbox.x))
    off.set("y", str(bbox.y))
    ext = etree.SubElement(xfrm, f"{{{NS_A}}}ext")
    ext.set("cx", str(bbox.cx))
    ext.set("cy", str(bbox.cy))


# ---------------------------------------------------------------------------
#  spTree reconstruction
# ---------------------------------------------------------------------------

def _build_element(ge):
    """Build an XML element from a GenomeElement."""
    if ge.tag == "sp":
        return _build_sp(ge)
    elif ge.tag == "cxnSp":
        return _build_cxn_sp(ge)
    elif ge.tag == "pic":
        return _build_pic(ge)
    elif ge.tag == "grpSp":
        return _build_grp_sp_open(ge)
    elif ge.tag == "graphicFrame":
        # Graphic frames (tables, charts, SmartArt) are complex —
        # we'll skip their content but preserve their position
        return _build_placeholder_gf(ge)
    else:
        return _build_sp(ge)  # fallback


def _build_placeholder_gf(ge):
    """Build a minimal graphicFrame placeholder (position only)."""
    # We can't fully reconstruct chart/table/SmartArt content from genome
    # alone — but we can show their position and size as a rectangle
    sp = etree.Element(f"{{{NS_P}}}sp")
    nv = etree.SubElement(sp, f"{{{NS_P}}}nvSpPr")
    cnv_pr = etree.SubElement(nv, f"{{{NS_P}}}cNvPr")
    cnv_pr.set("id", ge.shape_id or "1")
    cnv_pr.set("name", f"[GF] {ge.shape_name or ''}")
    etree.SubElement(nv, f"{{{NS_P}}}cNvSpPr")
    etree.SubElement(nv, f"{{{NS_P}}}nvPr")

    sp_pr = etree.SubElement(sp, f"{{{NS_P}}}spPr")
    _build_xfrm(ge, sp_pr)
    prst = etree.SubElement(sp_pr, f"{{{NS_A}}}prstGeom", prst="rect")
    etree.SubElement(prst, f"{{{NS_A}}}avLst")
    sf = etree.SubElement(sp_pr, f"{{{NS_A}}}solidFill")
    etree.SubElement(sf, f"{{{NS_A}}}srgbClr", val="E0E0E0")
    ln = etree.SubElement(sp_pr, f"{{{NS_A}}}ln", w="12700")
    sf2 = etree.SubElement(ln, f"{{{NS_A}}}solidFill")
    etree.SubElement(sf2, f"{{{NS_A}}}srgbClr", val="808080")
    etree.SubElement(ln, f"{{{NS_A}}}prstDash", val="dash")

    # Add label text
    tx = etree.SubElement(sp, f"{{{NS_A}}}txBody")
    bp = etree.SubElement(tx, f"{{{NS_A}}}bodyPr", anchor="ctr", wrap="square")
    etree.SubElement(tx, f"{{{NS_A}}}lstStyle")
    p = etree.SubElement(tx, f"{{{NS_A}}}p")
    pPr = etree.SubElement(p, f"{{{NS_A}}}pPr", algn="ctr")
    r = etree.SubElement(p, f"{{{NS_A}}}r")
    rPr = etree.SubElement(r, f"{{{NS_A}}}rPr", lang="en-US", sz="1200")
    etree.SubElement(rPr, f"{{{NS_A}}}solidFill").append(
        etree.Element(f"{{{NS_A}}}srgbClr", val="808080"))
    t = etree.SubElement(r, f"{{{NS_A}}}t")
    t.text = f"[{ge.semantic_type}]"

    return sp


def reconstruct_sp_tree(genome_elements, slide_w, slide_h):
    """Build a new spTree from genome elements.

    Rebuilds group hierarchy using parent_group_id (Gap 5) and
    group_xfrm (Gap 4). Elements are placed in their local coordinate
    space using local_bbox (Gap 1).
    """
    sp_tree = etree.Element(f"{{{NS_P}}}spTree")

    # grpSpPr (required root group)
    nv = etree.SubElement(sp_tree, f"{{{NS_P}}}nvGrpSpPr")
    cnv_pr = etree.SubElement(nv, f"{{{NS_P}}}cNvPr", id="1", name="")
    etree.SubElement(nv, f"{{{NS_P}}}cNvGrpSpPr")
    etree.SubElement(nv, f"{{{NS_P}}}nvPr")

    grp_sp_pr = etree.SubElement(sp_tree, f"{{{NS_P}}}grpSpPr")
    xfrm = etree.SubElement(grp_sp_pr, f"{{{NS_A}}}xfrm")
    etree.SubElement(xfrm, f"{{{NS_A}}}off", x="0", y="0")
    etree.SubElement(xfrm, f"{{{NS_A}}}ext",
                     cx=str(slide_w), cy=str(slide_h))
    etree.SubElement(xfrm, f"{{{NS_A}}}chOff", x="0", y="0")
    etree.SubElement(xfrm, f"{{{NS_A}}}chExt",
                     cx=str(slide_w), cy=str(slide_h))

    # Build group ID → XML element map and parent → children map
    group_xml_map = {}    # shape_id (int) -> grpSp XML element
    children_map = {}     # parent_group_id -> [(z_order, ge)]

    # Reassign unique IDs to avoid conflicts (SmartArt shapes may reuse IDs)
    next_id = [2]
    used_ids = set()

    def _assign_id(ge):
        orig_id = ge.shape_id
        try:
            int_id = int(orig_id) if orig_id else next_id[0]
        except (ValueError, TypeError):
            int_id = next_id[0]
        if int_id in used_ids or int_id < 2:
            int_id = next_id[0]
        while int_id in used_ids:
            int_id += 1
        used_ids.add(int_id)
        next_id[0] = max(next_id[0], int_id + 1)
        return str(int_id)

    # Skip master/layout elements
    slide_elements = [ge for ge in genome_elements
                      if ge.source not in ("master", "layout")]

    # First pass: build group XML elements
    for ge in slide_elements:
        if ge.tag == "grpSp":
            saved_id = ge.shape_id
            ge.shape_id = _assign_id(ge)
            grp_el = _build_grp_sp_open(ge)
            # Map original shape ID to XML element
            try:
                orig_int_id = int(saved_id) if saved_id else None
            except (ValueError, TypeError):
                orig_int_id = None
            if orig_int_id is not None:
                group_xml_map[orig_int_id] = grp_el
            ge.shape_id = saved_id

    # Second pass: build leaf elements and assign to parents
    for ge in slide_elements:
        if ge.tag == "grpSp":
            # Groups are parents, handle their placement below
            parent_gid = getattr(ge, 'parent_group_id', None)
            try:
                orig_int_id = int(ge.shape_id) if ge.shape_id else None
            except (ValueError, TypeError):
                orig_int_id = None
            if orig_int_id is not None and orig_int_id in group_xml_map:
                children_map.setdefault(parent_gid, []).append(
                    (ge.z_order, group_xml_map[orig_int_id]))
            continue

        saved_id = ge.shape_id
        ge.shape_id = _assign_id(ge)
        el = _build_element(ge)
        ge.shape_id = saved_id

        if el is not None:
            parent_gid = getattr(ge, 'parent_group_id', None)
            children_map.setdefault(parent_gid, []).append(
                (ge.z_order, el))

    # Third pass: assemble hierarchy bottom-up
    # First, add children to their group parents
    orphaned = []  # children referencing non-existent parents
    for gid, grp_el in group_xml_map.items():
        if gid in children_map:
            # Sort children by z-order
            for _, child_el in sorted(children_map[gid], key=lambda x: x[0]):
                grp_el.append(child_el)

    # Check for orphaned children (parent_group_id references a non-group
    # element like a graphicFrame). Promote them to top-level.
    for gid, children in children_map.items():
        if gid is not None and gid not in group_xml_map:
            orphaned.extend(children)

    # Add top-level elements (parent_group_id == None) + orphans to sp_tree
    top_level = children_map.get(None, []) + orphaned
    for _, el in sorted(top_level, key=lambda x: x[0]):
        sp_tree.append(el)

    return sp_tree


# ---------------------------------------------------------------------------
#  PPTX output
# ---------------------------------------------------------------------------

def inject_sp_tree(pptx_bytes, slide_index, new_sp_tree):
    """Replace the spTree in a PPTX and return the modified bytes."""
    import re

    buf_in = io.BytesIO(pptx_bytes)
    buf_out = io.BytesIO()

    # Find slide path
    with zipfile.ZipFile(buf_in, "r") as zf_in:
        pres_xml = etree.parse(zf_in.open("ppt/presentation.xml"))
        ns_p = "http://schemas.openxmlformats.org/presentationml/2006/main"
        ns_r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        sld_ids = list(pres_xml.find(f".//{{{ns_p}}}sldIdLst"))
        r_id = sld_ids[slide_index].get(f"{{{ns_r}}}id")

        pres_rels = etree.parse(zf_in.open("ppt/_rels/presentation.xml.rels"))
        ns_rel = "http://schemas.openxmlformats.org/package/2006/relationships"
        slide_path = None
        for rel in pres_rels.findall(f".//{{{ns_rel}}}Relationship"):
            if rel.get("Id") == r_id:
                target = rel.get("Target")
                slide_path = f"ppt/{target}" if not target.startswith("/") else target.lstrip("/")
                break

        # Read and modify slide XML
        slide_xml = etree.parse(zf_in.open(slide_path))
        old_sp_tree = slide_xml.find(f".//{{{ns_p}}}spTree")
        parent = old_sp_tree.getparent()
        idx = list(parent).index(old_sp_tree)
        parent.remove(old_sp_tree)
        parent.insert(idx, new_sp_tree)

        new_slide_bytes = etree.tostring(
            slide_xml, xml_declaration=True, encoding="UTF-8", standalone=True)

        # Write new zip
        with zipfile.ZipFile(buf_out, "w", zipfile.ZIP_DEFLATED) as zf_out:
            for item in zf_in.infolist():
                if item.filename == slide_path:
                    zf_out.writestr(item, new_slide_bytes)
                else:
                    zf_out.writestr(item, zf_in.read(item.filename))

    return buf_out.getvalue()


# ---------------------------------------------------------------------------
#  Main
# ---------------------------------------------------------------------------

def _count_slides(pptx_bytes):
    """Count slides in a PPTX file."""
    buf = io.BytesIO(pptx_bytes)
    with zipfile.ZipFile(buf, "r") as zf:
        pres_xml = etree.parse(zf.open("ppt/presentation.xml"))
        ns_p = "http://schemas.openxmlformats.org/presentationml/2006/main"
        sld_id_lst = pres_xml.find(f".//{{{ns_p}}}sldIdLst")
        return len(list(sld_id_lst)) if sld_id_lst is not None else 0


def process_file(pptx_path):
    stem = Path(pptx_path).stem

    with open(pptx_path, "rb") as f:
        pptx_bytes = f.read()

    n_slides = _count_slides(pptx_bytes)

    print(f"\n{'=' * 60}")
    print(f"  {stem}  ({n_slides} slide{'s' if n_slides != 1 else ''})")
    print(f"{'=' * 60}")

    out_bytes = pptx_bytes
    for slide_idx in range(n_slides):
        try:
            data = ingest_slide(out_bytes, slide_idx)
            flat = flatten_slide(data)
            genome = extract_genome(flat, data)
        except Exception as e:
            print(f"  Slide {slide_idx + 1}: FAILED — {e}")
            continue

        slide_elements = [g for g in genome if g.source not in ("master", "layout")]
        leaf_elements = [g for g in slide_elements if g.tag != "grpSp"]

        new_sp_tree = reconstruct_sp_tree(genome, data.slide_w, data.slide_h)
        reconstructed_count = len(list(new_sp_tree)) - 2

        print(f"  Slide {slide_idx + 1}: {len(genome)} genome, "
              f"{len(slide_elements)} slide, "
              f"{reconstructed_count} reconstructed")

        out_bytes = inject_sp_tree(out_bytes, slide_idx, new_sp_tree)

    out_name = f"{stem}_genome_reconstructed.pptx"
    out_path = os.path.join(_OUT_DIR, out_name)
    with open(out_path, "wb") as f:
        f.write(out_bytes)

    print(f"  Output: {out_path}")
    return out_path


def main():
    os.makedirs(_OUT_DIR, exist_ok=True)

    files = sys.argv[1:] if len(sys.argv) > 1 else [
        r"D:\Infotrain\Upload\f1.pptx",
        r"D:\Infotrain\Upload\f2.pptx",
        r"D:\Infotrain\Upload\f3.pptx",
        r"D:\Infotrain\Upload\t1.pptx",
        r"D:\Infotrain\Upload\t3.pptx",
        r"D:\Infotrain\Upload\t4.pptx",
        r"D:\Infotrain\Upload\circular_test.pptx",
        r"D:\Infotrain\Upload\Pyramid1.pptx",
        r"D:\Infotrain\Upload\Pyramid2.pptx",
    ]

    print("=" * 60)
    print("  GENOME RECONSTRUCTION VALIDATION")
    print("=" * 60)

    for path in files:
        if not os.path.exists(path):
            print(f"\n  SKIP (not found): {path}")
            continue
        try:
            process_file(path)
        except Exception as e:
            print(f"\n  ERROR on {Path(path).stem}: {e}")
            import traceback
            traceback.print_exc()

    print(f"\n{'=' * 60}")
    print(f"  Reconstructed files in: {_OUT_DIR}")
    print(f"  Compare each *_genome_reconstructed.pptx with the original")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
