"""Compare generated PPTX files against source — element-level diff."""

import sys
import os
from pathlib import Path
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lxml import etree
from pptx import Presentation

NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
}


def extract_elements(pptx_path):
    """Extract all shape elements from slide 1 with their properties."""
    prs = Presentation(pptx_path)
    slide = prs.slides[0]
    sp_tree = slide.shapes._spTree
    elements = []

    for el in sp_tree:
        tag = etree.QName(el).localname
        if tag in ('sp', 'grpSp', 'cxnSp', 'pic'):
            info = extract_element_info(el, tag)
            elements.append(info)
            # Also extract children of groups
            if tag == 'grpSp':
                for child in el:
                    ctag = etree.QName(child).localname
                    if ctag in ('sp', 'cxnSp', 'pic'):
                        child_info = extract_element_info(child, ctag)
                        child_info['parent'] = info.get('name', 'group')
                        elements.append(child_info)

    return elements


def extract_element_info(el, tag):
    """Extract key properties from a shape element."""
    info = {'tag': tag}

    # Name
    nvSpPr = el.find(f'.//p:cNvPr', NS) or el.find(f'p:nvSpPr/p:cNvPr', NS) or el.find(f'p:nvGrpSpPr/p:cNvPr', NS) or el.find(f'p:nvCxnSpPr/p:cNvPr', NS)
    if nvSpPr is None:
        # Try direct child search
        for child in el:
            for sub in child:
                if etree.QName(sub).localname == 'cNvPr':
                    nvSpPr = sub
                    break
    info['name'] = nvSpPr.get('name', '?') if nvSpPr is not None else '?'

    # Position/size
    xfrm = el.find(f'.//a:xfrm', NS)
    if xfrm is not None:
        off = xfrm.find('a:off', NS)
        ext = xfrm.find('a:ext', NS)
        if off is not None:
            info['x'] = int(off.get('x', 0))
            info['y'] = int(off.get('y', 0))
        if ext is not None:
            info['cx'] = int(ext.get('cx', 0))
            info['cy'] = int(ext.get('cy', 0))
        rot = xfrm.get('rot')
        if rot:
            info['rot'] = int(rot) / 60000.0

    # Preset geometry
    prstGeom = el.find('.//a:prstGeom', NS)
    if prstGeom is not None:
        info['geom'] = prstGeom.get('prst', '')

    # Fill
    spPr = el.find('p:spPr', NS)
    if spPr is not None:
        solid = spPr.find('a:solidFill', NS)
        if solid is not None:
            srgb = solid.find('a:srgbClr', NS)
            scheme = solid.find('a:schemeClr', NS)
            if srgb is not None:
                info['fill'] = f"#{srgb.get('val', '')}"
            elif scheme is not None:
                info['fill'] = f"scheme:{scheme.get('val', '')}"
        grad = spPr.find('a:gradFill', NS)
        if grad is not None:
            info['fill'] = 'gradient'
        if spPr.find('a:noFill', NS) is not None:
            info['fill'] = 'none'

        # Outline
        ln = spPr.find('a:ln', NS)
        if ln is not None:
            w = ln.get('w')
            if w:
                info['outline_w'] = int(w)

    # Text
    texts = []
    for t in el.iter(f'{{{NS["a"]}}}t'):
        if t.text and t.text.strip():
            texts.append(t.text.strip())
    if texts:
        info['text'] = ' | '.join(texts)

    return info


def emu_to_pt(v):
    return v / 12700


def compare(source_path, gen_path, label):
    """Compare source and generated slide."""
    src_els = extract_elements(source_path)
    gen_els = extract_elements(gen_path)

    print(f"\n{'='*70}")
    print(f"  {label}: {Path(gen_path).name}")
    print(f"{'='*70}")
    print(f"  Source elements: {len(src_els)}")
    print(f"  Generated elements: {len(gen_els)}")
    print(f"  Delta: {len(gen_els) - len(src_els):+d}")

    # Build name->info maps
    src_by_name = {}
    for e in src_els:
        n = e.get('name', '?')
        if n not in src_by_name:
            src_by_name[n] = e

    gen_by_name = {}
    for e in gen_els:
        n = e.get('name', '?')
        if n not in gen_by_name:
            gen_by_name[n] = e

    # Elements only in source
    only_src = set(src_by_name.keys()) - set(gen_by_name.keys())
    if only_src:
        print(f"\n  MISSING from generated ({len(only_src)}):")
        for n in sorted(only_src):
            e = src_by_name[n]
            pos = f"({emu_to_pt(e.get('x',0)):.0f}, {emu_to_pt(e.get('y',0)):.0f})"
            print(f"    - {n} [{e.get('geom','?')}] {pos} text='{e.get('text','')[:40]}'")

    # Elements only in generated
    only_gen = set(gen_by_name.keys()) - set(src_by_name.keys())
    if only_gen:
        print(f"\n  NEW in generated ({len(only_gen)}):")
        for n in sorted(only_gen):
            e = gen_by_name[n]
            pos = f"({emu_to_pt(e.get('x',0)):.0f}, {emu_to_pt(e.get('y',0)):.0f})"
            sz = f"{emu_to_pt(e.get('cx',0)):.0f}x{emu_to_pt(e.get('cy',0)):.0f}"
            print(f"    + {n} [{e.get('geom','?')}] {pos} {sz}pt fill={e.get('fill','')} text='{e.get('text','')[:40]}'")

    # Compare common elements
    common = set(src_by_name.keys()) & set(gen_by_name.keys())
    diffs = []
    for n in sorted(common):
        s = src_by_name[n]
        g = gen_by_name[n]
        el_diffs = []

        # Position
        for coord in ('x', 'y'):
            sv = s.get(coord, 0)
            gv = g.get(coord, 0)
            if abs(sv - gv) > 100:  # > 0.008pt tolerance
                el_diffs.append(f"{coord}: {emu_to_pt(sv):.1f} -> {emu_to_pt(gv):.1f}pt (d={emu_to_pt(gv-sv):+.1f})")

        # Size
        for dim in ('cx', 'cy'):
            sv = s.get(dim, 0)
            gv = g.get(dim, 0)
            if abs(sv - gv) > 100:
                el_diffs.append(f"{dim}: {emu_to_pt(sv):.1f} -> {emu_to_pt(gv):.1f}pt (d={emu_to_pt(gv-sv):+.1f})")

        # Fill
        sf = s.get('fill', '')
        gf = g.get('fill', '')
        if sf != gf:
            el_diffs.append(f"fill: {sf} -> {gf}")

        # Text
        st = s.get('text', '')
        gt = g.get('text', '')
        if st != gt:
            el_diffs.append(f"text: '{st[:30]}' -> '{gt[:30]}'")

        # Rotation
        sr = s.get('rot', 0)
        gr = g.get('rot', 0)
        if abs((sr or 0) - (gr or 0)) > 0.01:
            el_diffs.append(f"rot: {sr} -> {gr}")

        if el_diffs:
            diffs.append((n, s.get('geom', '?'), el_diffs))

    if diffs:
        print(f"\n  CHANGED ({len(diffs)} elements):")
        for name, geom, changes in diffs:
            print(f"    {name} [{geom}]:")
            for c in changes:
                print(f"      {c}")
    else:
        print(f"\n  No property changes in common elements.")


def main():
    source = sys.argv[1] if len(sys.argv) > 1 else 'D:/Infotrain/Upload/f1.pptx'
    out_dir = 'D:/Infotrain/Upload/generation_output'
    stem = Path(source).stem

    for label, suffix in [("ROUNDTRIP", "rt"), ("N-MINUS", "nm"), ("N-PLUS", "np")]:
        # Find the generated file
        matches = list(Path(out_dir).glob(f"{stem}_{suffix}_*.pptx"))
        if matches:
            compare(source, str(matches[0]), label)
        else:
            print(f"\n  {label}: no generated file found")

    # Also show source element inventory
    print(f"\n{'='*70}")
    print(f"  SOURCE INVENTORY: {Path(source).name}")
    print(f"{'='*70}")
    src_els = extract_elements(source)
    for e in src_els:
        pos = f"({emu_to_pt(e.get('x',0)):>6.0f}, {emu_to_pt(e.get('y',0)):>6.0f})"
        sz = f"{emu_to_pt(e.get('cx',0)):>5.0f}x{emu_to_pt(e.get('cy',0)):>5.0f}"
        fill = e.get('fill', '')[:20]
        text = e.get('text', '')[:30]
        geom = e.get('geom', e.get('tag', '?'))
        print(f"  {e.get('name','?'):<30s} [{geom:<12s}] {pos} {sz}pt fill={fill:<20s} '{text}'")


if __name__ == '__main__':
    main()
