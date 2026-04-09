"""Diagnostic script: debug group structure reconstruction for f1.pptx.

Investigates Group 2078 (funnel container) and Group 2079 (bullet list)
through detect -> learn -> generate to find where group structure breaks
during N+/N- generation.
"""

import sys
sys.stdout.reconfigure(encoding='utf-8')

import os
from pathlib import Path
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lxml import etree
from pptx import Presentation

from detect import detect_slide_genome
from learn import learn_template
from generate.engine import generate_elements
from generate.assembler import build_sp_tree, extract_original_sp_tree
from generate.contract import GenerationContract, StageContent
from generate.xml_ops import get_xfrm_values, extract_theme_color_map


PPTX_PATH = r'D:\Infotrain\Upload\f1.pptx'

NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'


def _el_name(xml_el):
    """Get the name attribute from an XML element's cNvPr."""
    if xml_el is None:
        return '<no-xml>'
    for ns in [NS_P, NS_A]:
        nvPr = xml_el.find(f'{{{ns}}}nvSpPr')
        if nvPr is None:
            nvPr = xml_el.find(f'{{{ns}}}nvGrpSpPr')
        if nvPr is None:
            nvPr = xml_el.find(f'{{{ns}}}nvCxnSpPr')
        if nvPr is None:
            nvPr = xml_el.find(f'{{{ns}}}nvPicPr')
        if nvPr is not None:
            cNvPr = nvPr.find(f'{{{ns}}}cNvPr')
            if cNvPr is not None:
                return cNvPr.get('name', '<unnamed>')
    # Try directly for group shapes
    tag = etree.QName(xml_el).localname
    if tag == 'grpSp':
        for ns in [NS_P]:
            nv = xml_el.find(f'{{{ns}}}nvGrpSpPr')
            if nv is not None:
                cnv = nv.find(f'{{{ns}}}cNvPr')
                if cnv is not None:
                    return cnv.get('name', '<unnamed-grp>')
    return f'<{tag}>'


def _grp_id(xml_el):
    """Get the id attribute from an XML element's cNvPr."""
    if xml_el is None:
        return '?'
    for ns in [NS_P, NS_A]:
        for sub in ['nvSpPr', 'nvGrpSpPr', 'nvCxnSpPr', 'nvPicPr']:
            nvPr = xml_el.find(f'{{{ns}}}{sub}')
            if nvPr is not None:
                cNvPr = nvPr.find(f'{{{ns}}}cNvPr')
                if cNvPr is not None:
                    return cNvPr.get('id', '?')
    return '?'


def _grp_name(xml_el):
    """Get name from a group element."""
    if xml_el is None:
        return '?'
    for ns in [NS_P]:
        nv = xml_el.find(f'{{{ns}}}nvGrpSpPr')
        if nv is not None:
            cnv = nv.find(f'{{{ns}}}cNvPr')
            if cnv is not None:
                return f"id={cnv.get('id','?')} name={cnv.get('name','?')}"
    return f'<py-id={id(xml_el)}>'


def section(title):
    print(f"\n{'='*70}")
    print(f"  {title}")
    print(f"{'='*70}\n")


def run():
    print(f"Loading {PPTX_PATH}...")
    with open(PPTX_PATH, 'rb') as f:
        pptx_bytes = f.read()

    prs = Presentation(PPTX_PATH)
    slide = prs.slides[0]
    sp_tree = slide.shapes._spTree
    w, h = prs.slide_width, prs.slide_height

    # ---------------------------------------------------------------
    #  DETECT
    # ---------------------------------------------------------------
    section("1. DETECTION")
    result = detect_slide_genome(sp_tree, w, h, pptx_path=PPTX_PATH, slide=slide)
    det = result.detection
    n = len(det.stages)
    print(f"Detected {n} stages, pattern={det.pattern_type}, "
          f"confidence={result.adjusted_confidence:.1%}")
    print(f"All elements: {len(det.all_elements)}")
    print(f"Companions: {len(det.companions)}")
    print(f"Connectors: {len(det.connectors)}")
    print(f"Fixed: {len(det.fixed)}")

    # ---------------------------------------------------------------
    #  GROUP CHAINS FOR ALL ELEMENTS
    # ---------------------------------------------------------------
    section("2. GROUP CHAINS (all elements)")
    for el in det.all_elements:
        chain_str = ' -> '.join(_grp_name(g) for g in el.group_chain) if el.group_chain else '<no group>'
        print(f"  idx={el.index:3d}  tag={el.tag:12s}  name={_el_name(el.xml_element):30s}  "
              f"group_chain=[{chain_str}]  "
              f"bbox=({el.bbox.x},{el.bbox.y},{el.bbox.cx},{el.bbox.cy})")

    # ---------------------------------------------------------------
    #  STAGE GROUP MEMBERSHIP
    # ---------------------------------------------------------------
    section("3. STAGE GROUP MEMBERSHIP")
    for si, stage in enumerate(det.stages):
        print(f"\n  --- Stage {si} ({len(stage)} elements) ---")
        for j, el in enumerate(stage):
            chain_str = ' -> '.join(_grp_name(g) for g in el.group_chain) if el.group_chain else '<no group>'
            print(f"    el[{j}] idx={el.index:3d} name={_el_name(el.xml_element):30s}  "
                  f"chain=[{chain_str}]")

    # ---------------------------------------------------------------
    #  LEARN
    # ---------------------------------------------------------------
    section("4. LEARN")
    spec = learn_template(det, det.all_elements, w, h, enriched=result)
    print(f"Learned: {spec.source_stage_count} stages, "
          f"{len(spec.progressions)} progressions, "
          f"{len(spec.companions)} companions, "
          f"{len(spec.connectors)} connectors, "
          f"{len(spec.fixed)} fixed")

    # ---------------------------------------------------------------
    #  stage_group_structure
    # ---------------------------------------------------------------
    section("5. spec.stage_group_structure")
    if spec.stage_group_structure:
        for si, groups in enumerate(spec.stage_group_structure):
            print(f"  Stage {si}: {groups}")
    else:
        print("  EMPTY -- no group structure captured!")

    # ---------------------------------------------------------------
    #  stage_container_rotation
    # ---------------------------------------------------------------
    section("6. spec.stage_container_rotation")
    print(f"  {spec.stage_container_rotation} degrees")

    # ---------------------------------------------------------------
    #  COMPANION DETAILS
    # ---------------------------------------------------------------
    section("7. COMPANION DETAILS (from detection)")
    for ci, comp in enumerate(det.companions):
        el = comp.element
        chain_str = ' -> '.join(_grp_name(g) for g in el.group_chain) if el.group_chain else '<no group>'
        print(f"  comp[{ci}] idx={el.index:3d} name={_el_name(el.xml_element):30s}  "
              f"anchor_stage={comp.anchor_stage}  "
              f"has_group_chain={bool(el.group_chain)}  "
              f"chain=[{chain_str}]")

    section("8. COMPANION SPECS (from learn)")
    for ci, cs in enumerate(spec.companions):
        print(f"  comp_spec[{ci}] purpose={cs.purpose!r:20s}  per_stage={cs.per_stage}  "
              f"anchor_stage={cs.anchor_stage}  group_id={cs.group_id!r}  "
              f"z_order={cs.z_order}  text={cs.text!r:.40s}")

    # ---------------------------------------------------------------
    #  FIXED DETAILS
    # ---------------------------------------------------------------
    section("9. FIXED ELEMENTS (from detection)")
    for fi, fixed_el in enumerate(det.fixed):
        chain_str = ' -> '.join(_grp_name(g) for g in fixed_el.group_chain) if fixed_el.group_chain else '<no group>'
        print(f"  fixed[{fi}] idx={fixed_el.index:3d} name={_el_name(fixed_el.xml_element):30s}  "
              f"has_group_chain={bool(fixed_el.group_chain)}  "
              f"chain=[{chain_str}]")

    section("10. FIXED SPECS (from learn)")
    for fi, fs in enumerate(spec.fixed):
        print(f"  fixed_spec[{fi}] purpose={fs.purpose!r:20s}  z_order={fs.z_order}  "
              f"text={fs.text!r:.40s}  is_hub={fs.is_hub}")

    # ---------------------------------------------------------------
    #  GENERATE N=3 (N-minus)
    # ---------------------------------------------------------------
    section("11. GENERATION N=3")
    _run_generation(spec, pptx_bytes, sp_tree, target_n=3, label="N=3")

    # ---------------------------------------------------------------
    #  GENERATE N=4 (roundtrip)
    # ---------------------------------------------------------------
    section("12. GENERATION N=4 (roundtrip)")
    _run_generation(spec, pptx_bytes, sp_tree, target_n=n, label=f"N={n} (roundtrip)")


def _run_generation(spec, pptx_bytes, original_sp_tree, target_n, label):
    """Run generation at a specific N and dump spTree structure."""
    theme_map = extract_theme_color_map(pptx_bytes)

    contract = GenerationContract(
        stage_count=target_n,
        stages=[StageContent(index=i) for i in range(target_n)],
    )

    # Generate elements
    stage_groups, comp_els, conn_els, fixed_els, _ = generate_elements(
        spec, contract, theme_map=theme_map)

    print(f"  {label} element counts:")
    print(f"    Stages: {len(stage_groups)}")
    for si, sg in enumerate(stage_groups):
        print(f"      stage[{si}]: {len(sg)} elements")
    print(f"    Companions: {len(comp_els)}")
    print(f"    Connectors: {len(conn_els)}")
    print(f"    Fixed: {len(fixed_els)}")

    # Build spTree
    orig_tree = extract_original_sp_tree(pptx_bytes, 0)
    sp_tree = build_sp_tree(
        stage_groups, comp_els, conn_els, fixed_els,
        original_sp_tree=orig_tree,
        spec=spec,
    )

    # Walk the spTree and show structure
    print(f"\n  {label} spTree structure:")
    _walk_sp_tree(sp_tree, indent=4)

    # Count grpSp elements
    grp_count = len(sp_tree.findall(f'.//{{{NS_P}}}grpSp'))
    print(f"\n  Total grpSp elements in spTree: {grp_count}")

    # Show top-level children
    print(f"\n  Top-level children of spTree ({len(list(sp_tree))} total):")
    for i, child in enumerate(sp_tree):
        tag = etree.QName(child).localname
        vals = get_xfrm_values(child)
        pos_str = f"({vals[0]},{vals[1]},{vals[2]},{vals[3]})" if vals else "n/a"
        name = _el_name(child)
        if tag == 'grpSp':
            grp_rot = _get_grp_rotation(child)
            n_children = sum(1 for c in child if etree.QName(c).localname
                             not in ('nvGrpSpPr', 'grpSpPr'))
            print(f"    [{i}] grpSp name={name}  rot={grp_rot:.1f}deg  "
                  f"children={n_children}  pos={pos_str}")
            # Show children of grpSp
            for j, gc in enumerate(child):
                gc_tag = etree.QName(gc).localname
                if gc_tag in ('nvGrpSpPr', 'grpSpPr'):
                    continue
                gc_vals = get_xfrm_values(gc)
                gc_pos = f"({gc_vals[0]},{gc_vals[1]},{gc_vals[2]},{gc_vals[3]})" if gc_vals else "n/a"
                gc_name = _el_name(gc)
                if gc_tag == 'grpSp':
                    inner_rot = _get_grp_rotation(gc)
                    inner_n = sum(1 for c2 in gc if etree.QName(c2).localname
                                  not in ('nvGrpSpPr', 'grpSpPr'))
                    print(f"      [{j}] grpSp name={gc_name}  rot={inner_rot:.1f}deg  "
                          f"children={inner_n}  pos={gc_pos}")
                    # One more level
                    for k, gc2 in enumerate(gc):
                        gc2_tag = etree.QName(gc2).localname
                        if gc2_tag in ('nvGrpSpPr', 'grpSpPr'):
                            continue
                        gc2_vals = get_xfrm_values(gc2)
                        gc2_pos = f"({gc2_vals[0]},{gc2_vals[1]},{gc2_vals[2]},{gc2_vals[3]})" if gc2_vals else "n/a"
                        gc2_name = _el_name(gc2)
                        print(f"        [{k}] {gc2_tag} name={gc2_name}  pos={gc2_pos}")
                else:
                    print(f"      [{j}] {gc_tag} name={gc_name}  pos={gc_pos}")
        else:
            print(f"    [{i}] {tag} name={name}  pos={pos_str}")


def _walk_sp_tree(el, indent=0):
    """Recursively walk and print spTree structure."""
    tag = etree.QName(el).localname
    prefix = ' ' * indent

    # Skip metadata subelements
    if tag in ('nvGrpSpPr', 'grpSpPr', 'nvSpPr', 'spPr', 'txBody',
               'nvCxnSpPr', 'nvPicPr', 'style', 'nvGrpSpPr'):
        return

    vals = get_xfrm_values(el)
    pos_str = f"pos=({vals[0]},{vals[1]},{vals[2]},{vals[3]})" if vals else ""
    name = _el_name(el) if tag not in ('spTree',) else ''

    if tag == 'grpSp':
        rot = _get_grp_rotation(el)
        grp_bbox = _get_grp_bbox(el)
        bbox_str = f"bbox=({grp_bbox})" if grp_bbox else ""
        print(f"{prefix}<grpSp name={name!r} rot={rot:.1f}deg {bbox_str}>")
        for child in el:
            _walk_sp_tree(child, indent + 2)
        print(f"{prefix}</grpSp>")
    elif tag in ('sp', 'cxnSp', 'pic', 'graphicFrame'):
        print(f"{prefix}<{tag} name={name!r} {pos_str}/>")
    elif tag == 'spTree':
        print(f"{prefix}<spTree>")
        for child in el:
            _walk_sp_tree(child, indent + 2)
        print(f"{prefix}</spTree>")


def _get_grp_rotation(grp_el):
    """Get rotation from a grpSp's xfrm."""
    grpSpPr = grp_el.find(f'{{{NS_P}}}grpSpPr')
    if grpSpPr is None:
        return 0.0
    xfrm = grpSpPr.find(f'{{{NS_A}}}xfrm')
    if xfrm is None:
        return 0.0
    rot_str = xfrm.get('rot', '0')
    try:
        return int(rot_str) / 60000.0
    except (ValueError, TypeError):
        return 0.0


def _get_grp_bbox(grp_el):
    """Get off/ext from a grpSp's xfrm as a string."""
    grpSpPr = grp_el.find(f'{{{NS_P}}}grpSpPr')
    if grpSpPr is None:
        return None
    xfrm = grpSpPr.find(f'{{{NS_A}}}xfrm')
    if xfrm is None:
        return None
    off = xfrm.find(f'{{{NS_A}}}off')
    ext = xfrm.find(f'{{{NS_A}}}ext')
    if off is None or ext is None:
        return None
    return (f"x={off.get('x','?')},y={off.get('y','?')},"
            f"cx={ext.get('cx','?')},cy={ext.get('cy','?')}")


if __name__ == '__main__':
    run()
