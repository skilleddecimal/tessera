"""Render visual_path outlines into a PPTX freeform shapes.

Builds a PPTX where every element is reconstructed purely from its
visual_path (evaluated geometry) — no preset names, no bbox rectangles.
This tests the fidelity of captured shape outline data.

Usage:
    python scripts/render_visual_paths.py D:/path/to/file.pptx
"""

import io
import math
import os
import sys
import zipfile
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

EMU = 1  # coordinates are already in EMUs


def _make_sp_tree(slide_w, slide_h):
    """Create an empty spTree."""
    nsmap = {"a": NS_A, "r": NS_R, "p": NS_P}
    sp_tree = etree.Element(f"{{{NS_P}}}spTree", nsmap=nsmap)

    # nvGrpSpPr
    nv = etree.SubElement(sp_tree, f"{{{NS_P}}}nvGrpSpPr")
    cnv_pr = etree.SubElement(nv, f"{{{NS_P}}}cNvPr")
    cnv_pr.set("id", "1")
    cnv_pr.set("name", "")
    etree.SubElement(nv, f"{{{NS_P}}}cNvGrpSpPr")
    etree.SubElement(nv, f"{{{NS_P}}}nvPr")

    # grpSpPr with identity transform
    grp_sp_pr = etree.SubElement(sp_tree, f"{{{NS_P}}}grpSpPr")
    xfrm = etree.SubElement(grp_sp_pr, f"{{{NS_A}}}xfrm")
    etree.SubElement(xfrm, f"{{{NS_A}}}off", x="0", y="0")
    etree.SubElement(xfrm, f"{{{NS_A}}}ext", cx=str(slide_w), cy=str(slide_h))
    etree.SubElement(xfrm, f"{{{NS_A}}}chOff", x="0", y="0")
    etree.SubElement(xfrm, f"{{{NS_A}}}chExt", cx=str(slide_w), cy=str(slide_h))

    return sp_tree


def _visual_path_to_freeform(ge, shape_id):
    """Convert a GenomeElement's visual_path into a freeform sp element.

    The shape is positioned at 0,0 with slide dimensions as extent,
    since the visual_path coordinates are already in slide-space.
    The actual outline is defined by the custGeom path.
    """
    vp = ge.visual_path
    if not vp or not vp.sub_paths:
        return None

    sp = etree.Element(f"{{{NS_P}}}sp")

    # nvSpPr
    nv = etree.SubElement(sp, f"{{{NS_P}}}nvSpPr")
    cnv_pr = etree.SubElement(nv, f"{{{NS_P}}}cNvPr")
    cnv_pr.set("id", str(shape_id))
    cnv_pr.set("name", f"Path {shape_id}")
    etree.SubElement(nv, f"{{{NS_P}}}cNvSpPr")
    etree.SubElement(nv, f"{{{NS_P}}}nvPr")

    # spPr — compute bbox from actual points, custGeom for the outline
    sp_pr = etree.SubElement(sp, f"{{{NS_A}}}spPr")

    # Compute tight bounding box from all points in the visual_path
    # (rotation is already baked into the points)
    all_pts = []
    for sub_path in vp.sub_paths:
        for seg in sub_path:
            all_pts.extend(seg.points)

    if not all_pts:
        return None

    xs = [p[0] for p in all_pts]
    ys = [p[1] for p in all_pts]
    bx = min(xs)
    by = min(ys)
    bcx = max(xs) - bx
    bcy = max(ys) - by

    # Ensure non-zero extent
    if bcx < 1:
        bcx = 1
    if bcy < 1:
        bcy = 1

    xfrm = etree.SubElement(sp_pr, f"{{{NS_A}}}xfrm")
    etree.SubElement(xfrm, f"{{{NS_A}}}off", x=str(int(bx)), y=str(int(by)))
    etree.SubElement(xfrm, f"{{{NS_A}}}ext", cx=str(int(bcx)), cy=str(int(bcy)))

    # custGeom — translate points from slide-space to shape-local space
    cust_geom = etree.SubElement(sp_pr, f"{{{NS_A}}}custGeom")
    etree.SubElement(cust_geom, f"{{{NS_A}}}avLst")
    etree.SubElement(cust_geom, f"{{{NS_A}}}gdLst")
    etree.SubElement(cust_geom, f"{{{NS_A}}}ahLst")
    etree.SubElement(cust_geom, f"{{{NS_A}}}cxnLst")

    # Path coordinate space matches extent
    path_lst = etree.SubElement(cust_geom, f"{{{NS_A}}}pathLst")

    for sub_path in vp.sub_paths:
        if not sub_path:
            continue

        path_el = etree.SubElement(path_lst, f"{{{NS_A}}}path")
        path_el.set("w", str(int(bcx)))
        path_el.set("h", str(int(bcy)))

        for seg in sub_path:
            if seg.seg_type == "moveTo":
                if seg.points:
                    mv = etree.SubElement(path_el, f"{{{NS_A}}}moveTo")
                    pt = etree.SubElement(mv, f"{{{NS_A}}}pt")
                    pt.set("x", str(int(seg.points[0][0] - bx)))
                    pt.set("y", str(int(seg.points[0][1] - by)))

            elif seg.seg_type == "lineTo":
                if seg.points:
                    ln = etree.SubElement(path_el, f"{{{NS_A}}}lnTo")
                    pt = etree.SubElement(ln, f"{{{NS_A}}}pt")
                    pt.set("x", str(int(seg.points[0][0] - bx)))
                    pt.set("y", str(int(seg.points[0][1] - by)))

            elif seg.seg_type == "cubicBezTo":
                if len(seg.points) >= 3:
                    cb = etree.SubElement(path_el, f"{{{NS_A}}}cubicBezTo")
                    for px, py in seg.points[:3]:
                        pt = etree.SubElement(cb, f"{{{NS_A}}}pt")
                        pt.set("x", str(int(px - bx)))
                        pt.set("y", str(int(py - by)))

            elif seg.seg_type == "quadBezTo":
                if len(seg.points) >= 2:
                    qb = etree.SubElement(path_el, f"{{{NS_A}}}quadBezTo")
                    for px, py in seg.points[:2]:
                        pt = etree.SubElement(qb, f"{{{NS_A}}}pt")
                        pt.set("x", str(int(px - bx)))
                        pt.set("y", str(int(py - by)))

            elif seg.seg_type == "arcTo":
                if seg.arc_params:
                    arc = etree.SubElement(path_el, f"{{{NS_A}}}arcTo")
                    arc.set("wR", str(int(seg.arc_params.get("wR", 0))))
                    arc.set("hR", str(int(seg.arc_params.get("hR", 0))))
                    arc.set("stAng", str(int(seg.arc_params.get("stAng", 0))))
                    arc.set("swAng", str(int(seg.arc_params.get("swAng", 0))))

            elif seg.seg_type == "close":
                etree.SubElement(path_el, f"{{{NS_A}}}close")

    # Fill — light blue semi-transparent so shapes are visible
    # (XSD order: fill must come before ln)
    solid_fill = etree.SubElement(sp_pr, f"{{{NS_A}}}solidFill")
    srgb_fill = etree.SubElement(solid_fill, f"{{{NS_A}}}srgbClr", val="4472C4")
    etree.SubElement(srgb_fill, f"{{{NS_A}}}alpha", val="30000")  # 30% opacity

    # Outline — black line
    ln = etree.SubElement(sp_pr, f"{{{NS_A}}}ln", w="12700")
    etree.SubElement(etree.SubElement(ln, f"{{{NS_A}}}solidFill"),
                     f"{{{NS_A}}}srgbClr", val="000000")

    return sp


def build_visual_path_slide(genome, slide_w, slide_h):
    """Build an spTree containing only visual_path freeforms."""
    sp_tree = _make_sp_tree(slide_w, slide_h)

    shape_id = 2
    built = 0
    skipped = 0

    for ge in genome:
        if ge.source in ("master", "layout"):
            continue
        if ge.tag == "grpSp":
            # Groups have fallback bbox paths — skip them
            continue

        sp = _visual_path_to_freeform(ge, shape_id)
        if sp is not None:
            sp_tree.append(sp)
            shape_id += 1
            built += 1
        else:
            skipped += 1

    return sp_tree, built, skipped


def inject_sp_tree(pptx_bytes, slide_index, new_sp_tree):
    """Replace the spTree in a PPTX and return modified bytes."""
    buf_in = io.BytesIO(pptx_bytes)
    buf_out = io.BytesIO()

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

        slide_xml = etree.parse(zf_in.open(slide_path))
        old_sp_tree = slide_xml.find(f".//{{{ns_p}}}spTree")
        parent = old_sp_tree.getparent()
        idx = list(parent).index(old_sp_tree)
        parent.remove(old_sp_tree)
        parent.insert(idx, new_sp_tree)

        new_slide_bytes = etree.tostring(
            slide_xml, xml_declaration=True, encoding="UTF-8", standalone=True)

        with zipfile.ZipFile(buf_out, "w", zipfile.ZIP_DEFLATED) as zf_out:
            for item in zf_in.infolist():
                if item.filename == slide_path:
                    zf_out.writestr(item, new_slide_bytes)
                else:
                    zf_out.writestr(item, zf_in.read(item.filename))

    return buf_out.getvalue()


def main():
    os.makedirs(_OUT_DIR, exist_ok=True)

    files = sys.argv[1:] if len(sys.argv) > 1 else [
        r"D:\Infotrain\Upload\f1.pptx",
    ]

    for path in files:
        if not os.path.exists(path):
            print(f"SKIP (not found): {path}")
            continue

        stem = Path(path).stem
        print(f"\n{'=' * 60}")
        print(f"  {stem} — Visual Path Fidelity Test")
        print(f"{'=' * 60}")

        with open(path, "rb") as f:
            pptx_bytes = f.read()

        data = ingest_slide(pptx_bytes, 0)
        flat = flatten_slide(data)
        genome = extract_genome(flat, data)

        sp_tree, built, skipped = build_visual_path_slide(
            genome, data.slide_w, data.slide_h)

        print(f"  Shapes built from visual_path: {built}")
        print(f"  Skipped (no visual_path): {skipped}")

        out_bytes = inject_sp_tree(pptx_bytes, 0, sp_tree)

        out_name = f"{stem}_visual_paths.pptx"
        out_path = os.path.join(_OUT_DIR, out_name)
        with open(out_path, "wb") as f:
            f.write(out_bytes)

        print(f"  Output: {out_path}")


if __name__ == "__main__":
    main()
