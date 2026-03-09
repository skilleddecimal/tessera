#!/usr/bin/env python3
"""Detailed 3-stage analysis: exact cap-to-shell alignment at each transition."""
from pptx import Presentation
from lxml import etree

NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'

def full_analysis(fname, label):
    prs = Presentation(fname)
    slide = prs.slides[0]
    sp_tree = slide._element.find('{%s}cSld/{%s}spTree' % (NS_P, NS_P))
    parent = None
    for top_el in sp_tree:
        if top_el.tag.split('}')[-1] == 'grpSp':
            sgs = top_el.findall('{%s}grpSp' % NS_P)
            if len(sgs) >= 2:
                parent = top_el
                break
    if not parent: return

    p_xfrm = parent.find('{%s}grpSpPr/{%s}xfrm' % (NS_P, NS_A))
    px = int(p_xfrm.find('{%s}off' % NS_A).get('x'))
    py = int(p_xfrm.find('{%s}off' % NS_A).get('y'))
    pcx = int(p_xfrm.find('{%s}ext' % NS_A).get('cx'))
    pcy = int(p_xfrm.find('{%s}ext' % NS_A).get('cy'))
    pchx = int(p_xfrm.find('{%s}chOff' % NS_A).get('x'))
    pchy = int(p_xfrm.find('{%s}chOff' % NS_A).get('y'))
    pchcx = int(p_xfrm.find('{%s}chExt' % NS_A).get('cx'))
    pchcy = int(p_xfrm.find('{%s}chExt' % NS_A).get('cy'))
    psx = pcx / pchcx if pchcx else 1
    psy = pcy / pchcy if pchcy else 1

    print(f"\n{'='*90}")
    print(f"  {label}: {fname}")
    print(f"{'='*90}")

    all_stages = []
    for si, sg in enumerate(parent.findall('{%s}grpSp' % NS_P)):
        xfrm = sg.find('{%s}grpSpPr/{%s}xfrm' % (NS_P, NS_A))
        if xfrm is None: continue
        gx = int(xfrm.find('{%s}off' % NS_A).get('x'))
        gy = int(xfrm.find('{%s}off' % NS_A).get('y'))
        gcx = int(xfrm.find('{%s}ext' % NS_A).get('cx'))
        gcy = int(xfrm.find('{%s}ext' % NS_A).get('cy'))
        gchx = int(xfrm.find('{%s}chOff' % NS_A).get('x'))
        gchy = int(xfrm.find('{%s}chOff' % NS_A).get('y'))
        gchcx = int(xfrm.find('{%s}chExt' % NS_A).get('cx'))
        gchcy = int(xfrm.find('{%s}chExt' % NS_A).get('cy'))

        sg_slide_y = py + (gy - pchy) * psy
        sg_slide_cy = gcy * psy
        sg_slide_x = px + (gx - pchx) * psx
        sg_slide_cx = gcx * psx

        shapes = []
        for child in sg.findall('{%s}sp' % NS_P):
            sp_pr = child.find('{%s}spPr' % NS_P)
            if sp_pr is None: continue
            c_xfrm = sp_pr.find('{%s}xfrm' % NS_A)
            if c_xfrm is None: continue
            c_off = c_xfrm.find('{%s}off' % NS_A)
            c_ext = c_xfrm.find('{%s}ext' % NS_A)
            if c_off is None or c_ext is None: continue

            cx_val = int(c_off.get('x'))
            cy_val = int(c_off.get('y'))
            ccx = int(c_ext.get('cx'))
            ccy = int(c_ext.get('cy'))

            slide_x = px + (gx + cx_val - gchx - pchx) * psx
            slide_y = py + (gy + cy_val - gchy - pchy) * psy
            slide_cx = ccx * psx
            slide_cy = ccy * psy

            is_shell = ccx >= gchcx * 0.95

            fill = None
            solid_fill = sp_pr.find('{%s}solidFill' % NS_A)
            if solid_fill is not None:
                srgb = solid_fill.find('{%s}srgbClr' % NS_A)
                if srgb is not None:
                    fill = '#' + srgb.get('val', '000000')

            nv = child.find('{%s}nvSpPr/{%s}cNvPr' % (NS_P, NS_P))
            name = nv.get('name', '') if nv is not None else ''

            shapes.append({
                'name': name, 'role': 'shell' if is_shell else 'cap',
                'fill': fill,
                'slide_x': slide_x, 'slide_y': slide_y,
                'slide_cx': slide_cx, 'slide_cy': slide_cy,
                'slide_right': slide_x + slide_cx,
                'slide_bottom': slide_y + slide_cy,
            })

        all_stages.append({
            'idx': si, 'shapes': shapes,
            'slide_y': sg_slide_y, 'slide_cy': sg_slide_cy,
            'slide_x': sg_slide_x, 'slide_cx': sg_slide_cx,
        })

    for st in all_stages:
        print(f"\n  Stage {st['idx']+1} (group: cx={st['slide_cx']:,.0f} y={st['slide_y']:,.0f}..{st['slide_y']+st['slide_cy']:,.0f}):")
        for s in st['shapes']:
            print(f"    [{s['role']:5s}] {s['name']:20s} fill={str(s['fill']):8s}"
                  f"  x=[{s['slide_x']:>10,.0f}..{s['slide_right']:>10,.0f}] cx={s['slide_cx']:>9,.0f}"
                  f"  y=[{s['slide_y']:>10,.0f}..{s['slide_bottom']:>10,.0f}] cy={s['slide_cy']:>9,.0f}")

    print(f"\n  TRANSITION DETAILS:")
    for i in range(len(all_stages)-1):
        curr = all_stages[i]
        nxt = all_stages[i+1]
        print(f"\n  --- Stage {i+1} -> {i+2} ---")

        curr_shells = [s for s in curr['shapes'] if s['role'] == 'shell']
        curr_caps = [s for s in curr['shapes'] if s['role'] == 'cap']
        nxt_shells = [s for s in nxt['shapes'] if s['role'] == 'shell']

        if curr_caps and nxt_shells:
            for cap in curr_caps:
                widest_nxt_shell = max(nxt_shells, key=lambda s: s['slide_cx'])
                shell_top = widest_nxt_shell['slide_y']
                print(f"    Cap {cap['name']:15s}: x=[{cap['slide_x']:>10,.0f}..{cap['slide_right']:>10,.0f}]"
                      f"  y=[{cap['slide_y']:>10,.0f}..{cap['slide_bottom']:>10,.0f}]"
                      f"  extends {cap['slide_bottom']-shell_top:+,.0f} below next shell top")

            widest_cap = max(curr_caps, key=lambda s: s['slide_cx'])
            widest_shell = max(nxt_shells, key=lambda s: s['slide_cx'])
            overshoot_l = widest_shell['slide_x'] - widest_cap['slide_x']
            overshoot_r = widest_cap['slide_right'] - widest_shell['slide_right']
            print(f"    Width: cap_cx={widest_cap['slide_cx']:,.0f} vs shell_cx={widest_shell['slide_cx']:,.0f}"
                  f"  overshoot L={overshoot_l:+,.0f} R={overshoot_r:+,.0f}")

        if i == 0 and not curr_caps:
            print(f"    (Lid stage)")
            for s in curr_shells:
                for ns in nxt_shells:
                    cover = s['slide_bottom'] - ns['slide_y']
                    print(f"    Lid {s['name']} bottom={s['slide_bottom']:,.0f} vs shell top={ns['slide_y']:,.0f}"
                          f" -> covers {cover:+,.0f} EMU ({cover*96/914400:+.1f}px)")


full_analysis('data/uploadfunnel.pptx', 'SOURCE 4-stage')
full_analysis('output/funnel_3stage_identity.pptx', '3-STAGE IDENTITY')
